"""Gateway parsing, outage state machine, load-test grading/busy check and seasonal analyzer.

Run from the repo root with tests/run_unit.sh (throwaway container, tmpfs /data).
Also runnable as a plain script.
"""
import json
import math
import os
import sys
import tempfile
from zoneinfo import ZoneInfo

# Refuse to run against a live data volume (tests/run_unit.sh mounts an empty tmpfs at /data).
if os.environ.get("ISM_TEST_ALLOW_DATA") != "1" and any(
    os.path.exists(p) for p in ("/data/outages.jsonl", "/data/prometheus/wal", "/data/prometheus/chunks_head")
):
    sys.exit("refusing to run: /data holds real monitor data; use tests/run_unit.sh (or set ISM_TEST_ALLOW_DATA=1)")
os.environ["ENRICH"] = "false"  # no network lookups in tests
os.environ.pop("GATEWAY_IP", None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "monitor"))

import analyzer  # noqa: E402
import gateway  # noqa: E402
import loadtest  # noqa: E402
import outage_logger  # noqa: E402
from prometheus_client import REGISTRY  # noqa: E402

GW = "192.168.1.1"
ROUTE = (
    "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
    "eth0\t000012AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n"
    "eth0\t00000000\t0101A8C0\t0003\t0\t0\t0\t00000000\t0\t0\t0\n"
)


def _events(path):
    with open(path) as fh:
        return [json.loads(line) for line in fh if line.startswith("{")]


def _log(threshold=3):
    path = os.path.join(tempfile.mkdtemp(), "outages.jsonl")
    return outage_logger.OutageLog(path=path, threshold=threshold, gateway_ip=GW), path


def _scope_active(scope):
    return REGISTRY.get_sample_value("ism_outage_active", {"scope": scope})


# --- gateway detection ---------------------------------------------------------
def test_parse_proc_route():
    assert gateway.parse_proc_route(ROUTE) == GW
    # Docker bridge route seen inside the container on Docker Desktop
    assert gateway.parse_proc_route(ROUTE.replace("0101A8C0", "010012AC")) == "172.18.0.1"
    assert gateway.parse_proc_route(ROUTE.splitlines()[0] + "\n" + ROUTE.splitlines()[1]) is None


def test_detect_env_override_and_auto():
    tmp = os.path.join(tempfile.mkdtemp(), "route")
    with open(tmp, "w") as fh:
        fh.write(ROUTE)
    assert gateway.detect({"GATEWAY_IP": "10.20.30.1"}, tmp) == ("10.20.30.1", "env")
    assert gateway.detect({}, tmp) == (GW, "auto")
    assert gateway.detect({}, "/nonexistent/route") == (None, "none")
    # Bridge-networked container: the default route is Docker's bridge, which always
    # answers; probing it as the router would hide every LAN outage.
    with open(tmp, "w") as fh:
        fh.write(ROUTE.replace("0101A8C0", "010012AC"))  # 172.18.0.1
    assert gateway.detect({}, tmp) == (None, "none")
    assert gateway.detect({"GATEWAY_IP": "172.20.0.1"}, tmp) == ("172.20.0.1", "env")  # explicit setting wins


def test_role():
    gateway.GATEWAY_IP = GW
    try:
        assert gateway.role(GW) == "gateway"
        assert gateway.role(f"http://{GW}:80/x") == "gateway"
        assert gateway.role("1.1.1.1") == "internet"
    finally:
        gateway.GATEWAY_IP = None
    assert gateway.role(GW) == "internet"  # no gateway known


# --- outage state machine ------------------------------------------------------
def test_debounce():
    log, path = _log(threshold=3)
    down = {GW: 1, "1.1.1.1": 0, "8.8.8.8": 0}
    log.record(down, now=100)
    log.record(down, now=130)
    assert not os.path.exists(path) or _events(path) == []  # 2 fails < threshold
    log.record({GW: 1, "1.1.1.1": 1, "8.8.8.8": 1}, now=160)  # recovery resets the count
    log.record(down, now=190)
    log.record(down, now=220)
    assert not os.path.exists(path) or _events(path) == []
    log.record(down, now=250)
    starts = [e for e in _events(path) if e["event"] == "outage_start"]
    scope = [e for e in starts if e.get("scope") == "internet"]
    assert len(scope) == 1 and scope[0]["start"] == 190  # backdated to the first failure
    assert scope[0]["start_iso"].endswith("+00:00")
    assert {e.get("target") for e in starts} >= {"1.1.1.1", "8.8.8.8", "internet"}


def test_lan_vs_internet():
    log, path = _log(threshold=1)
    log.record({GW: 0, "1.1.1.1": 0}, now=10)  # gateway dead -> LAN, not internet
    ev = _events(path)
    assert [e["scope"] for e in ev if "scope" in e] == ["lan"]
    assert _scope_active("lan") == 1 and _scope_active("internet") == 0
    log.record({GW: 1, "1.1.1.1": 0}, now=40)  # gateway back, internet still down
    ev = _events(path)[len(ev):]
    assert {(e["event"], e["scope"]) for e in ev if "scope" in e} == {("outage_end", "lan"), ("outage_start", "internet")}
    assert _scope_active("lan") == 0 and _scope_active("internet") == 1
    log.record({GW: 1, "1.1.1.1": 1}, now=100)
    end = [e for e in _events(path) if e.get("scope") == "internet" and e["event"] == "outage_end"][0]
    assert end["duration_seconds"] == 60
    assert REGISTRY.get_sample_value("ism_outage_last_duration_seconds", {"scope": "internet"}) == 60
    assert _scope_active("internet") == 0


def _capture_alerts():
    sent = []
    orig = outage_logger._notify
    outage_logger._notify = sent.append
    return sent, lambda: setattr(outage_logger, "_notify", orig)


def test_record_truth_table():
    """(gateway, internet) -> open scopes and alerts. A dead gateway is a LAN outage, never internet."""
    sent, restore = _capture_alerts()
    try:
        #  gw inet  lan internet
        for gw, inet, lan, internet in [(1, 1, 0, 0), (1, 0, 0, 1), (0, 1, 1, 0), (0, 0, 1, 0)]:
            sent.clear()
            log, path = _log(threshold=1)
            log.record({GW: gw, "1.1.1.1": inet, "8.8.8.8": inet}, now=10)
            case = (gw, inet)
            assert (_scope_active("lan"), _scope_active("internet")) == (lan, internet), case
            targets = {e.get("target") for e in _events(path)} if os.path.exists(path) else set()
            assert ("internet" in targets) == bool(internet), case
            assert [a.split(" at ")[0] for a in sent] == (["🔴 Internet (all providers) DOWN"] if internet else []), case
            if not gw:
                assert not targets & {"1.1.1.1", "8.8.8.8", "internet"}, case  # nothing internet-side opens
    finally:
        restore()


def test_lossy_gateway_blames_local_network():
    """Internet failures while the gateway loses >= 50 % of its pings are a local-network outage."""
    sent, restore = _capture_alerts()
    try:
        #  gw_loss inet  lan internet
        for gw_loss, inet, lan, internet in [(0.7, 0, 1, 0), (0.5, 0, 1, 0), (1.0, 0, 1, 0),
                                             (0.3, 0, 0, 1), (None, 0, 0, 1), (0.7, 1, 0, 0)]:
            sent.clear()
            log, path = _log(threshold=1)
            log.record({GW: 1, "1.1.1.1": inet, "8.8.8.8": inet}, now=10, gw_loss=gw_loss)
            case = (gw_loss, inet)
            assert (_scope_active("lan"), _scope_active("internet")) == (lan, internet), case
            events = _events(path) if os.path.exists(path) else []
            assert {e.get("target") for e in events} & {GW} == set(), case  # it answered: the target is not down
            assert bool([e for e in events if e.get("target") in ("1.1.1.1", "internet")]) == bool(internet), case
            assert bool(sent) == bool(internet), case
    finally:
        restore()


def test_cycle_passes_gateway_loss_to_outage_log():
    from concurrent.futures import ThreadPoolExecutor
    from icmplib import Host
    monitor = _monitor()
    seen = []
    orig = (monitor._PROBES["ping"], monitor.PING_TARGETS, monitor.DNS_TARGETS, monitor.HTTP_TARGETS,
            monitor.OUTAGES.record, monitor.OUTAGES.gateway)
    monitor._PROBES["ping"] = lambda t: Host(t, 10, [1.0, 1.0, 1.0]) if t == "192.0.2.1" else None
    monitor.PING_TARGETS, monitor.DNS_TARGETS, monitor.HTTP_TARGETS = ["192.0.2.1", "192.0.2.9"], [], []
    monitor.OUTAGES.record = lambda states, **kw: seen.append((states, kw))
    monitor.OUTAGES.gateway = "192.0.2.1"
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            monitor.run_cycle(pool)
        assert seen == [({"192.0.2.1": 1, "192.0.2.9": 0}, {"gw_loss": 0.7})]
    finally:
        (monitor._PROBES["ping"], monitor.PING_TARGETS, monitor.DNS_TARGETS, monitor.HTTP_TARGETS,
         monitor.OUTAGES.record, monitor.OUTAGES.gateway) = orig


def test_gateway_dies_mid_isp_outage_stays_one_outage():
    log, path = _log(threshold=1)
    log.record({GW: 1, "1.1.1.1": 0}, now=0)    # ISP outage opens
    log.record({GW: 0, "1.1.1.1": 0}, now=30)   # router dies too: internet state held
    log.record({GW: 1, "1.1.1.1": 0}, now=60)   # router back, ISP still down
    assert _scope_active("internet") == 1
    log.record({GW: 1, "1.1.1.1": 1}, now=90)
    ev = _events(path)
    for key in (("scope", "internet"), ("target", "internet"), ("target", "1.1.1.1")):
        inet = [e for e in ev if outage_logger._key(e) == key]
        assert [e["event"] for e in inet] == ["outage_start", "outage_end"], key
        assert inet[-1]["duration_seconds"] == 90
    lan = [e for e in ev if e.get("scope") == "lan"]
    assert [e["event"] for e in lan] == ["outage_start", "outage_end"] and lan[-1]["duration_seconds"] == 30


def test_restart_closes_interrupted_outage_without_alert():
    sent, restore = _capture_alerts()
    try:
        log, path = _log(threshold=1)
        log.record({GW: 1, "1.1.1.1": 0}, now=1000)  # internet outage opens
        log.record({GW: 1, "1.1.1.1": 0}, now=1030)  # last cycle before the monitor dies
        sent.clear()
        log = outage_logger.OutageLog(path=path, threshold=1, gateway_ip=GW)  # restart much later
        ends = [e for e in _events(path) if e["event"] == "outage_end"]
        assert {e.get("scope") or e.get("target") for e in ends} == {"internet", "1.1.1.1"}
        assert all(e["interrupted"] is True and e["end"] == 1030 and e["duration_seconds"] == 30 for e in ends)
        assert sent == []  # no RESTORED alert for monitor downtime
        assert _scope_active("internet") == 0
        assert REGISTRY.get_sample_value("ism_outage_last_duration_seconds", {"scope": "internet"}) == 30
        n = len(_events(path))
        log.record({GW: 1, "1.1.1.1": 1}, now=5000)  # first cycle after restart: nothing left to close
        assert len(_events(path)) == n and sent == []
    finally:
        restore()


def test_resume_hand_written_log():
    log, path = _log(threshold=3)
    with open(path, "w") as fh:
        fh.write(json.dumps({"event": "outage_start", "scope": "internet", "start": 500.0}) + "\n")
        fh.write(json.dumps({"event": "outage_start", "target": "1.1.1.1", "start": 400.0}) + "\n")
        fh.write(json.dumps({"event": "outage_end", "target": "1.1.1.1", "start": 400.0, "end": 450.0}) + "\n")
        fh.write("not json\n")
    os.utime(path, (650, 650))  # last heartbeat before the restart
    log = outage_logger.OutageLog(path=path, threshold=3, gateway_ip=GW)
    assert _scope_active("internet") == 0
    end = _events(path)[-1]
    assert end == {**end, "event": "outage_end", "scope": "internet", "start": 500.0, "end": 650,
                   "duration_seconds": 150.0, "interrupted": True}
    assert not [e for e in _events(path)[3:] if e.get("target") == "1.1.1.1"]  # closed one stays closed


def test_restart_keeps_last_duration():
    log, path = _log(threshold=1)
    log.record({GW: 0, "1.1.1.1": 0}, now=0)
    log.record({GW: 1, "1.1.1.1": 1}, now=90)  # 90 s lan outage completed
    outage_logger.OutageLog(path=path, threshold=1, gateway_ip=GW)  # monitor restart
    assert REGISTRY.get_sample_value("ism_outage_last_duration_seconds", {"scope": "lan"}) == 90
    assert REGISTRY.get_sample_value("ism_outage_last_duration_seconds", {"scope": "internet"}) == 0


# --- load-test grading and busy check ------------------------------------------
def test_grade_boundaries():
    # DSLReports/Waveform bands: A+ <5 and A <30 -> A, B <60, C <200, D <400, F >=400
    for ms, grade in [(0, 5), (4.9, 5), (5, 5), (29.9, 5), (30, 4), (59.9, 4), (60, 3), (199.9, 3),
                      (200, 2), (399.9, 2), (400, 1), (900, 1)]:
        assert loadtest._grade(ms) == grade, ms


def test_busy():
    assert loadtest.busy([10] * 10 + [31])[0] is True
    assert loadtest.busy([10] * 10 + [29])[0] is False
    assert loadtest.busy([10, 500])[0] is False  # not enough history -> never block
    loadtest._RTT.clear()
    loadtest.note_rtt([math.nan, math.nan])
    assert len(loadtest._RTT) == 0
    loadtest.note_rtt([20.0, math.nan, 40.0])
    assert list(loadtest._RTT) == [30.0]


def test_loadtest_failure_exports_nan_and_retries_once():
    import subprocess
    assert math.isnan(REGISTRY.get_sample_value("internet_speedtest_download_mbps"))
    assert math.isnan(REGISTRY.get_sample_value("internet_bufferbloat_grade"))
    calls, sleeps = [], []
    orig = (subprocess.run, loadtest.time.sleep, loadtest._RTT.copy())
    loadtest._RTT.clear()

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 2, "", "Couldn't resolve host name")

    def fake_sleep(s):
        sleeps.append(s)
        if len(sleeps) > 3:
            raise StopIteration

    subprocess.run, loadtest.time.sleep = fake_run, fake_sleep
    try:
        loadtest.run()
    except StopIteration:
        pass
    finally:
        subprocess.run, loadtest.time.sleep = orig[0], orig[1]
        loadtest._RTT.extend(orig[2])
    # start delay, quick retry, then back to the full interval (no retry storm)
    assert sleeps[1:] == [loadtest.RETRY_DELAY, loadtest.LOADTEST_INTERVAL, loadtest.RETRY_DELAY]
    assert len(calls) == 3
    assert math.isnan(REGISTRY.get_sample_value("internet_speedtest_download_mbps"))


def _monitor():
    # Importing monitor builds its OutageLog: point the default path at a temp
    # file so the test never touches the real /data/outages.jsonl.
    defaults = outage_logger.OutageLog.__init__.__defaults__
    outage_logger.OutageLog.__init__.__defaults__ = (os.path.join(tempfile.mkdtemp(), "o.jsonl"),) + defaults[1:]
    try:
        import monitor
    finally:
        outage_logger.OutageLog.__init__.__defaults__ = defaults
    return monitor


def test_watchdog_stall_is_no_data_not_outage():
    monitor = _monitor()
    fed = []
    monitor.OUTAGES.record = lambda *a, **k: fed.append(a)
    lbl = {"target": "1.1.1.1", "owner": "Cloudflare", "role": "internet"}
    monitor.TARGET_UP.labels(*lbl.values()).set(1)
    monitor._LAST_CYCLE[0] = 1000.0
    monitor._watchdog_tick(1000.0 + monitor.STALL_THRESHOLD - 1)  # not stalled yet
    assert REGISTRY.get_sample_value("internet_up", lbl) == 1
    monitor._watchdog_tick(1000.0 + monitor.STALL_THRESHOLD + 1)
    assert fed == []  # a stall is unknown, never fed to the outage log as failures
    assert REGISTRY.get_sample_value("internet_up", lbl) is None  # no data, not 0 and not a frozen 1


# --- seasonal analyzer -----------------------------------------------------------
def test_bucket_uses_tz():
    orig = analyzer.LOCAL_TZ
    try:
        analyzer.LOCAL_TZ = ZoneInfo("America/New_York")
        assert analyzer._bucket(0) == (2, 19)  # Thu 1970-01-01 00:00 UTC = Wed 19:00 in New York
        analyzer.LOCAL_TZ = ZoneInfo("Europe/Berlin")
        assert analyzer._bucket(0) == (3, 1)  # Thu 01:00 CET
        assert analyzer._bucket(1_783_000_000) == (3, 15)  # 2026-07-02 13:46 UTC = Thu 15:46 CEST (DST)
    finally:
        analyzer.LOCAL_TZ = orig


def test_pick_samples():
    orig = analyzer.MIN_SAMPLES
    analyzer.MIN_SAMPLES = 3
    try:
        now = (0, 18)  # Monday 18:00
        assert analyzer.pick_samples({(0, 18): [1, 2, 3], (1, 18): [4], (2, 9): [5]}, now) == [1, 2, 3]
        assert sorted(analyzer.pick_samples({(0, 18): [1], (1, 18): [4, 6], (2, 9): [5]}, now)) == [1, 4, 6]
        assert sorted(analyzer.pick_samples({(0, 18): [1], (2, 9): [5]}, now)) == [1, 5]
        assert analyzer.pick_samples({}, now) == []
    finally:
        analyzer.MIN_SAMPLES = orig


def test_loadtest_missing_loaded_latency_is_nan_not_previous_run():
    import subprocess
    run = {"download": {"bandwidth": 1e6, "bytes": 10, "latency": {"iqm": 30.0}},
           "upload": {"bandwidth": 1e6, "bytes": 10, "latency": {"iqm": 40.0}}, "ping": {"latency": 20.0}}
    orig = (subprocess.run, loadtest._BYTES_STATE)
    loadtest._BYTES_STATE = os.path.join(tempfile.mkdtemp(), "bytes.json")  # never the real /data file
    subprocess.run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, json.dumps(run), "")
    try:
        assert loadtest._run_once()
        assert REGISTRY.get_sample_value("internet_bufferbloat_grade") == 5  # 40 - 20 = 20 ms -> A
        del run["upload"]["latency"]  # next run: only the download direction measured
        assert loadtest._run_once()
        assert REGISTRY.get_sample_value("internet_bufferbloat_down_latency_ms") == 30.0
        assert math.isnan(REGISTRY.get_sample_value("internet_bufferbloat_up_latency_ms"))  # not the old 40
        assert math.isnan(REGISTRY.get_sample_value("internet_bufferbloat_grade"))  # needs both directions
        assert json.load(open(loadtest._BYTES_STATE))["download"] >= 20
    finally:
        subprocess.run, loadtest._BYTES_STATE = orig


def test_partial_log_tail_does_not_swallow_next_event():
    log, path = _log(threshold=1)
    with open(path, "w") as fh:
        fh.write('{"event": "outage_end", "sco')  # crash mid-write, no newline
    log.record({GW: 1, "1.1.1.1": 0}, now=100)  # internet outage opens
    lines = open(path).read().splitlines()
    assert lines[0] == '{"event": "outage_end", "sco' and json.loads(lines[1])["event"] == "outage_start"
    os.utime(path, (130, 130))
    outage_logger.OutageLog(path=path, threshold=1, gateway_ip=GW)  # restart sees the start and closes it
    events = [json.loads(line) for line in open(path).read().splitlines()[1:]]  # past the crash fragment
    assert any(e.get("scope") == "internet" and e["event"] == "outage_end" for e in events)


# --- probe cycle -----------------------------------------------------------------
def test_expired_probe_never_overwrites_and_is_not_stacked():
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    monitor = _monitor()
    release, calls = threading.Event(), []

    def hung_ping(target):
        calls.append(target)
        release.wait(5)
        return SimpleNamespace(packet_loss=0.0, min_rtt=1.0, avg_rtt=2.0, max_rtt=3.0, jitter=0.5, packets_received=10)  # "up", too late

    orig = (monitor._PROBES["ping"], monitor.PING_TARGETS, monitor.DNS_TARGETS, monitor.HTTP_TARGETS,
            monitor.PROBE_DEADLINE, monitor.OUTAGES.record)
    monitor._PROBES["ping"], monitor.PING_TARGETS, monitor.DNS_TARGETS, monitor.HTTP_TARGETS = hung_ping, ["192.0.2.7"], [], []
    monitor.PROBE_DEADLINE, monitor.OUTAGES.record = 0.1, lambda *a, **k: None
    lbl = {"target": "192.0.2.7", "owner": "", "role": "internet"}
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            monitor.run_cycle(pool)
            assert monitor.LATEST_UP["192.0.2.7"] == 0 and REGISTRY.get_sample_value("internet_up", lbl) == 0
            monitor.run_cycle(pool)  # still hung: not submitted again, still DOWN
            assert calls == ["192.0.2.7"]
            release.set()
            monitor._INFLIGHT[("ping", "192.0.2.7")].result(1)
            # the late "up" result was never published
            assert monitor.LATEST_UP["192.0.2.7"] == 0 and REGISTRY.get_sample_value("internet_up", lbl) == 0
            monitor.PROBE_DEADLINE = 2
            monitor.run_cycle(pool)  # a fresh probe that answers in time is published
            assert REGISTRY.get_sample_value("internet_up", lbl) == 1
            assert REGISTRY.get_sample_value("internet_ping_rtt_avg_ms", lbl) == 2.0
    finally:
        release.set()
        (monitor._PROBES["ping"], monitor.PING_TARGETS, monitor.DNS_TARGETS, monitor.HTTP_TARGETS,
         monitor.PROBE_DEADLINE, monitor.OUTAGES.record) = orig


def test_http_time_covers_the_whole_request():
    import time
    from datetime import timedelta
    from types import SimpleNamespace
    monitor = _monitor()

    def slow_get(url, timeout):  # headers fast, body slow: requests reads the body inside get()
        time.sleep(0.3)
        return SimpleNamespace(elapsed=timedelta(milliseconds=5), content=b"x")

    orig = monitor.requests.get
    monitor.requests.get = slow_get
    try:
        assert monitor.probe_http("https://example.test/") >= 300
    finally:
        monitor.requests.get = orig


def test_down_labels_never_block_on_enrichment():
    import threading
    import enrich
    orig = (enrich.ENRICH, enrich.meta, dict(enrich._PEEKED), set(enrich._PENDING))
    release = threading.Event()
    lookups = []

    def slow_meta(target):  # background lookup still running until released
        lookups.append(target)
        release.wait(5)
        enrich._CACHE[target] = ("h", "Late")

    enrich.ENRICH, enrich.meta = True, slow_meta
    try:
        assert enrich.peek("8.8.8.8") == "Google"  # well-known, fixed, no lookup
        assert enrich.peek("203.0.113.9") == "unknown"  # returns at once, lookup pending
        assert enrich.peek("203.0.113.9") == "unknown"
        release.set()
        for t in threading.enumerate():
            if t.name == "enrich":
                t.join(5)
        assert enrich.peek("203.0.113.9") == "Late"  # not stuck on "unknown" until restart
        enrich._CACHE["203.0.113.9"] = ("h", "Other")
        assert enrich.peek("203.0.113.9") == "Late"  # resolved name stays fixed
        assert lookups == ["203.0.113.9"]  # one background lookup per target
    finally:
        release.set()
        enrich.ENRICH, enrich.meta = orig[0], orig[1]
        enrich._PEEKED.clear()
        enrich._PEEKED.update(orig[2])
        enrich._PENDING.clear()
        enrich._PENDING.update(orig[3])
        enrich._CACHE.pop("203.0.113.9", None)


def test_owner_change_drops_unknown_series():
    monitor = _monitor()
    owners = iter(["unknown", "Late"])
    orig = monitor.enrich.peek
    monitor.enrich.peek = lambda host: next(owners)
    try:
        monitor._publish("dns", "late.test", 5.0)
        assert REGISTRY.get_sample_value("internet_dns_lookup_ms", {"host": "late.test", "owner": "unknown", "role": "internet"}) == 5.0
        monitor._publish("dns", "late.test", 6.0)
        assert REGISTRY.get_sample_value("internet_dns_lookup_ms", {"host": "late.test", "owner": "unknown", "role": "internet"}) is None
        assert REGISTRY.get_sample_value("internet_dns_lookup_ms", {"host": "late.test", "owner": "Late", "role": "internet"}) == 6.0
    finally:
        monitor.enrich.peek = orig
        monitor._OWNER_SEEN.pop("late.test", None)
        monitor.DNS_LOOKUP.remove("late.test", "Late", "internet")


def test_ping_math_and_single_reply_jitter_is_unknown():
    from icmplib import Host
    monitor = _monitor()
    lbl = {"target": "192.0.2.8", "owner": "", "role": "internet"}

    def got(name):
        return REGISTRY.get_sample_value(name, lbl)

    monitor._publish_ping("192.0.2.8", Host("192.0.2.8", 10, [10.0, 14.0, 11.0]))  # 7 of 10 lost
    assert (got("internet_ping_packet_loss_ratio"), got("internet_ping_rtt_min_ms"), got("internet_ping_rtt_max_ms")) == (0.7, 10.0, 14.0)
    assert got("internet_ping_rtt_avg_ms") == round(35 / 3, 3)
    assert got("internet_ping_jitter_ms") == 3.5  # (|10-14| + |14-11|) / 2
    monitor._publish_ping("192.0.2.8", Host("192.0.2.8", 10, [12.0]))  # one reply: up, jitter not measurable
    assert got("internet_up") == 1 and got("internet_ping_rtt_avg_ms") == 12.0 and got("internet_ping_packet_loss_ratio") == 0.9
    assert math.isnan(got("internet_ping_jitter_ms"))  # was 0.0: read as "perfectly stable"
    monitor._publish_ping("192.0.2.8", None)
    assert got("internet_up") == 0 and got("internet_ping_packet_loss_ratio") == 1.0 and math.isnan(got("internet_ping_rtt_avg_ms"))


def test_stall_threshold_follows_probe_timing():
    monitor = _monitor()
    assert monitor.STALL_THRESHOLD == max(60, 2 * max(monitor.PROBE_INTERVAL, monitor.PROBE_DEADLINE))
    assert REGISTRY.get_sample_value("ism_probe_stale_after_seconds") == monitor.STALL_THRESHOLD


# --- seasonal coverage -------------------------------------------------------------
def test_weeks_covered_counts_only_same_hour_previous_weeks():
    from types import SimpleNamespace
    week, now = 604800, 1_783_000_000.0
    assert analyzer.weeks_covered([now - 60, now - 1200], now) == 0  # current hour only
    assert analyzer.weeks_covered([now - 60, now - week + 900, now - week - 900, now - 2 * week], now) == 2
    series = [{"metric": {"target": "1.1.1.1"}, "values": [[now - 3 * 3600 - 300 * i, "10"] for i in range(30)]}]
    resp = SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"data": {"result": series}})
    from datetime import timezone
    orig = (analyzer.requests.get, analyzer.time, analyzer.MIN_SAMPLES, analyzer.LOCAL_TZ)
    analyzer.requests.get, analyzer.time, analyzer.MIN_SAMPLES = (lambda *a, **k: resp), SimpleNamespace(time=lambda: now), 12
    analyzer.LOCAL_TZ = timezone.utc  # now = 13:46 UTC
    try:
        analyzer._update_once()  # 30 samples, all other hours: a baseline, but not a seasonal one
        assert REGISTRY.get_sample_value("internet_latency_seasonal_samples", {"target": "1.1.1.1"}) == 30
        assert REGISTRY.get_sample_value("ism_seasonal_weeks_covered", {"target": "1.1.1.1"}) == 0
        series[0]["values"] += [[now - week + 600, "11"]]  # 1 sample last week: too few, still the fallback
        analyzer._update_once()
        assert REGISTRY.get_sample_value("internet_latency_seasonal_samples", {"target": "1.1.1.1"}) == 31
        assert REGISTRY.get_sample_value("ism_seasonal_weeks_covered", {"target": "1.1.1.1"}) == 0  # was 1: fallback shown as seasonal
        series[0]["values"] += [[now - week + 600 - 300 * i, "11"] for i in range(1, 12)]  # 13:01-13:56 last week
        analyzer._update_once()
        assert REGISTRY.get_sample_value("internet_latency_seasonal_samples", {"target": "1.1.1.1"}) == 12
        assert REGISTRY.get_sample_value("internet_latency_seasonal_expected_ms", {"target": "1.1.1.1"}) == 11
        assert REGISTRY.get_sample_value("ism_seasonal_weeks_covered", {"target": "1.1.1.1"}) == 1
    finally:
        analyzer.requests.get, analyzer.time, analyzer.MIN_SAMPLES, analyzer.LOCAL_TZ = orig


def test_seasonal_baseline_excludes_the_live_hour():
    """The expectation is compared with live RTT, so it must not be built from this hour's own samples."""
    from datetime import timezone
    from types import SimpleNamespace
    week, now = 604800, 1_782_997_200.0 + 3599  # last second of a UTC hour
    last_week = [[now - week - 300 * i, "10"] for i in range(12)]
    this_hour = [[now - 300 * i, "100"] for i in range(12)]  # a slow hour, live
    series = [{"metric": {"target": "1.1.1.1"}, "values": last_week + this_hour}]
    resp = SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"data": {"result": series}})
    orig = (analyzer.requests.get, analyzer.time, analyzer.MIN_SAMPLES, analyzer.LOCAL_TZ)
    analyzer.requests.get, analyzer.time = (lambda *a, **k: resp), SimpleNamespace(time=lambda: now)
    analyzer.MIN_SAMPLES, analyzer.LOCAL_TZ = 12, timezone.utc
    try:
        analyzer._update_once()
        lbl = {"target": "1.1.1.1"}
        assert REGISTRY.get_sample_value("internet_latency_seasonal_expected_ms", lbl) == 10  # was 55 = median of both
        assert REGISTRY.get_sample_value("internet_latency_seasonal_samples", lbl) == 12
        assert REGISTRY.get_sample_value("ism_seasonal_weeks_covered", lbl) == 1
    finally:
        analyzer.requests.get, analyzer.time, analyzer.MIN_SAMPLES, analyzer.LOCAL_TZ = orig


# --- settings UI and .env ------------------------------------------------------------
def _settings(env_text=""):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "settings"))
    import app as settings  # noqa: E402
    settings.ENV_PATH = os.path.join(tempfile.mkdtemp(), ".env")  # never the mounted /config/.env
    with open(settings.ENV_PATH, "w") as fh:
        fh.write(env_text)
    settings._supervisorctl = lambda *a: "monitor: started"
    from flask.testing import FlaskClient

    class Client(FlaskClient):  # every POST must carry the page's CSRF token
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.environ_base["HTTP_X_CSRF_TOKEN"] = settings.TOKEN

    settings.app.test_client_class = Client
    return settings


def test_envfile_values_are_literal_data():
    settings = _settings("# comment\nTZ=UTC  # inline\nexport PING_COUNT=10\nPATH=/evil\nLD_PRELOAD=/x.so\n")
    import envfile
    nasty = "https://a.test/?x=1&y=$(touch /tmp/pwned)`id`;b #c"
    envfile.write({"HTTP_TARGETS": nasty, "TZ": "Europe/Berlin"}, settings.ENV_PATH)
    text = open(settings.ENV_PATH).read()
    assert "# comment\n" in text and "TZ=Europe/Berlin\n" in text
    assert f"HTTP_TARGETS='{nasty}'\n" in text  # single-quoted: compose and envfile both read it literally
    env = envfile.read(settings.ENV_PATH)
    assert env["HTTP_TARGETS"] == nasty and env["PING_COUNT"] == "10"
    assert "PATH" not in env and "LD_PRELOAD" not in env  # never loaded into a program's environment
    assert envfile.read(os.devnull) == {}
    for line, want in [("A='x # y'", "x # y"), ('A="q\\"z"', 'q"z'), ("A=$HOME", "$HOME"), ("A=", "")]:
        assert envfile.parse_line(line) == ("A", want), line
    environ = {"PROBE_INTERVAL_SECONDS": "", "TZ": "UTC"}  # compose env_file copied a blank
    envfile.apply(environ, {"PROBE_INTERVAL_SECONDS": "", "TZ": "Europe/Berlin", "X": "$(id)"})
    assert environ == {"TZ": "Europe/Berlin", "X": "$(id)"}  # blank = unset = program default; no expansion
    entry = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "entrypoint.sh")).read()
    assert ". /config/.env" not in entry and "envfile.py" in entry


def test_settings_page_shows_defaults_and_save_keeps_unset_keys():
    settings = _settings("GATEWAY_IP=192.168.1.1\n")
    client = settings.app.test_client()
    page = client.get("/settings").get_data(as_text=True)
    assert 'data-key="PROBE_INTERVAL_SECONDS" data-type="number"\n                   value="30"' in page
    assert 'data-key="LOADTEST_ENABLED" data-type="toggle"\n                     checked' in page  # default on
    # A form that submits every field unchanged writes nothing (no PROBE_INTERVAL_SECONDS= blanks).
    every = settings.effective(settings.read_env())
    r = client.post("/api/save", json={"settings": every, "restart": True})
    assert r.status_code == 200 and r.get_json()["saved"] == [] and r.get_json()["restarted"] == {}
    assert open(settings.ENV_PATH).read() == "GATEWAY_IP=192.168.1.1\n"
    assert settings.effective({"PROBE_INTERVAL_SECONDS": ""})["PROBE_INTERVAL_SECONDS"] == "30"  # an old blank shows its default


def test_settings_server_validation():
    settings = _settings("PROBE_INTERVAL_SECONDS=30\n")
    client = settings.app.test_client()
    for bad in ({"PROBE_INTERVAL_SECONDS": ""}, {"PROBE_INTERVAL_SECONDS": "2"}, {"PING_COUNT": "1.5"},
                {"NOT_A_SETTING": "1"}, {"LD_PRELOAD": "/x.so"}, {"TZ": "a'b"}, {"CALLMEBOT_APIKEY": "a\nPATH=/x"},
                {"LOADTEST_ENABLED": "maybe"}, {"WHATSAPP_PROVIDER": "sms"},
                {"PROBE_INTERVAL_SECONDS": "10"},  # default pings need 25.5 s: false outages every cycle
                {"PING_COUNT": "50", "PING_PACKET_TIMEOUT_SECONDS": "10"}, {"HTTP_TIMEOUT_SECONDS": "30", "PING_COUNT": "1"}):
        r = client.post("/api/save", json={"settings": bad, "restart": True})
        assert r.status_code == 400 and r.get_json()["errors"], bad
    assert open(settings.ENV_PATH).read() == "PROBE_INTERVAL_SECONDS=30\n"  # nothing written
    r = client.post("/api/save", json={"settings": {"PROBE_INTERVAL_SECONDS": "120", "PING_COUNT": "10"}})
    assert r.status_code == 200 and r.get_json()["saved"] == ["PROBE_INTERVAL_SECONDS"]
    assert settings.read_env()["PROBE_INTERVAL_SECONDS"] == "120"


def test_gateway_change_restarts_lanscan():
    settings = _settings()
    assert settings.restarts_for({"GATEWAY_IP": "10.20.30.1"}) == ["lanscan", "monitor"]
    assert settings.restarts_for({"LAN_SUBNET": "10.20.30.0/24"}) == ["lanscan"]
    restarted = []
    settings.restart_programs = lambda names: restarted.extend(names) or {}
    settings.app.test_client().post("/api/save", json={"settings": {"GATEWAY_IP": "10.20.30.1"}, "restart": True})
    assert restarted == ["lanscan", "monitor"]
    assert settings.app.test_client().post("/api/restart", json={"containers": ["all", "monitor"]}).status_code == 200
    assert restarted[2:] == ["monitor"]  # unknown program names dropped


def test_feature_enabled_gauge():
    import notifier
    assert REGISTRY.get_sample_value("ism_feature_enabled", {"feature": "loadtest"}) == int(loadtest.LOADTEST_ENABLED)
    notifier.ALERTS_ENABLED, notifier.PROVIDER = True, "callmebot"
    notifier.CALLMEBOT_PHONE = notifier.CALLMEBOT_APIKEY = ""
    assert not notifier.configured()
    notifier.CALLMEBOT_PHONE = notifier.CALLMEBOT_APIKEY = "x"
    assert notifier.configured()
    notifier.ALERTS_ENABLED = False
    assert not notifier.configured()


# --- second review round -------------------------------------------------------------
def _analyze(series, now, tz):
    from types import SimpleNamespace
    resp = SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"data": {"result": series}})
    orig = (analyzer.requests.get, analyzer.time, analyzer.MIN_SAMPLES, analyzer.LOCAL_TZ)
    analyzer.requests.get, analyzer.time = (lambda *a, **k: resp), SimpleNamespace(time=lambda: now)
    analyzer.MIN_SAMPLES, analyzer.LOCAL_TZ = 12, tz
    try:
        analyzer._update_once()
    finally:
        analyzer.requests.get, analyzer.time, analyzer.MIN_SAMPLES, analyzer.LOCAL_TZ = orig


def test_seasonal_target_with_no_usable_samples_is_cleared():
    from datetime import timezone
    now, lbl = 1_783_000_000.0, {"target": "192.0.2.5"}
    _analyze([{"metric": lbl, "values": [[now - 7200 - 300 * i, "52.6"] for i in range(12)]}], now, timezone.utc)
    assert REGISTRY.get_sample_value("internet_latency_seasonal_expected_ms", lbl) == 52.6
    _analyze([{"metric": lbl, "values": [[now - 7200 - 300 * i, "NaN"] for i in range(12)]}], now, timezone.utc)
    assert REGISTRY.get_sample_value("internet_latency_seasonal_expected_ms", lbl) is None  # was a stale 52.6
    assert REGISTRY.get_sample_value("internet_latency_seasonal_samples", lbl) == 0  # was a stale 12


def test_seasonal_dst_repeated_hour_is_not_a_previous_week():
    """Autumn clock change: 02:00-03:00 local happens twice; the first pass is today, not last week."""
    lbl = {"target": "192.0.2.6"}
    now = 1_792_893_300.0  # 2026-10-25 01:55 UTC = second 02:55 in Berlin (CET)
    first_pass = [[1_792_886_400.0 + 300 * i, "100"] for i in range(12)]  # 00:00-00:55 UTC = first 02:00-02:55 CEST
    _analyze([{"metric": lbl, "values": first_pass}], now, ZoneInfo("Europe/Berlin"))
    assert REGISTRY.get_sample_value("internet_latency_seasonal_expected_ms", lbl) is None  # was 100 from today
    assert REGISTRY.get_sample_value("ism_seasonal_weeks_covered", lbl) == 0


def test_internet_answering_through_dead_gateway_ends_internet_outage():
    #  case: (states while the gateway is down, internet keys expected up afterwards)
    for inet_up, ended in [({"1.1.1.1": 1, "8.8.8.8": 1}, {"internet", "1.1.1.1", "8.8.8.8"}),
                           ({"1.1.1.1": 1, "8.8.8.8": 0}, {"internet", "1.1.1.1"}),
                           ({"1.1.1.1": 0, "8.8.8.8": 0}, set())]:
        log, path = _log(threshold=1)
        log.record({GW: 1, "1.1.1.1": 0, "8.8.8.8": 0}, now=0)  # ISP outage opens
        log.record({GW: 0, **inet_up}, now=60)                  # router stops answering pings
        log.record({GW: 1, "1.1.1.1": 1, "8.8.8.8": 1}, now=660)
        ends = {e.get("target") or e["scope"]: e["duration_seconds"] for e in _events(path) if e["event"] == "outage_end"}
        for name in ("internet", "1.1.1.1", "8.8.8.8"):
            assert ends[name] == (60 if name in ended else 660), (inet_up, name)
        assert ends["lan"] == 600, inet_up  # lan accounting unchanged
    # pending (not yet open): an answer through a dead gateway resets the debounce too
    log, path = _log(threshold=3)
    log.record({GW: 1, "1.1.1.1": 0}, now=0)
    log.record({GW: 1, "1.1.1.1": 0}, now=30)
    log.record({GW: 0, "1.1.1.1": 1}, now=60)
    log.record({GW: 1, "1.1.1.1": 0}, now=90)
    assert not os.path.exists(path)  # was: held count 2, third failure opened an outage at 0


def test_failed_traceroute_drops_old_hops():
    import path
    from types import SimpleNamespace
    hop = SimpleNamespace(distance=1, address="192.168.1.1", avg_rtt=12.0, packet_loss=0.0)
    lbl = {"target": "192.0.2.4", "hop": "1", "address": "192.168.1.1", "host": "192.168.1.1", "owner": ""}
    orig = path.traceroute
    try:
        path.traceroute = lambda *a, **k: [hop]
        path._probe("192.0.2.4")
        assert REGISTRY.get_sample_value("internet_path_hop_rtt_avg_ms", lbl) == 12.0
        path.traceroute = lambda *a, **k: (_ for _ in ()).throw(OSError("network unreachable"))
        path._probe("192.0.2.4")
        assert REGISTRY.get_sample_value("internet_path_hop_rtt_avg_ms", lbl) is None  # was a stale 12
        assert REGISTRY.get_sample_value("internet_path_hop_loss_ratio", lbl) is None
    finally:
        path.traceroute = orig


def test_role_ipv6_gateway():
    gateway.GATEWAY_IP = "2001:db8::1"
    try:
        assert gateway.role("2001:db8::1") == "gateway"  # was "internet": split at the first colon
        assert gateway.role("http://[2001:db8::1]:80/x") == "gateway"
        assert gateway.role("2001:db8::2") == "internet"
    finally:
        gateway.GATEWAY_IP = None


def test_parse_proc_route_prefers_lowest_metric():
    head, _, default = ROUTE.splitlines()
    wifi = default.replace("0101A8C0", "011E140A").replace("\t0\t00000000", "\t600\t00000000")  # 10.20.30.1, metric 600
    wired = default.replace("\t0\t00000000", "\t100\t00000000")  # 192.168.1.1, metric 100
    assert gateway.parse_proc_route("\n".join([head, wifi, wired])) == GW
    assert gateway.parse_proc_route("\n".join([head, wired, wifi])) == GW


def test_reverse_dns_leaves_default_socket_timeout_alone():
    import socket
    import enrich
    orig = (socket.getdefaulttimeout(), enrich.socket.gethostbyaddr)
    socket.setdefaulttimeout(None)
    enrich.socket.gethostbyaddr = lambda ip: ("h.example", [], [ip])
    try:
        assert enrich._reverse_dns("192.0.2.3") == "h.example"
        assert socket.getdefaulttimeout() is None  # was 2 s for every later socket in the process
    finally:
        socket.setdefaulttimeout(orig[0])
        enrich.socket.gethostbyaddr = orig[1]


if __name__ == "__main__":
    tests =[v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"{len(tests)} passed")
