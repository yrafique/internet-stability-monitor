"""Download/upload throughput and bufferbloat measurements via the Ookla Speedtest CLI."""
import json
import math
import os
import statistics
import subprocess
import time
from collections import deque

from prometheus_client import Counter, Gauge

LOADTEST_ENABLED = os.environ.get("LOADTEST_ENABLED", "true").lower() in ("1", "true", "yes", "on")
LOADTEST_INTERVAL = int(os.environ.get("LOADTEST_INTERVAL_SECONDS", "10800"))
# Skip a run when the link is already busy: latest internet RTT > BUSY_FACTOR x
# the rolling median of the last BASELINE_SAMPLES probe cycles (~1h at 30s).
BUSY_FACTOR = float(os.environ.get("LOADTEST_BUSY_FACTOR", "3"))
BASELINE_SAMPLES = int(os.environ.get("LOADTEST_BASELINE_SAMPLES", "120"))
_RTT: deque[float] = deque(maxlen=BASELINE_SAMPLES + 1)
START_DELAY = int(os.environ.get("LOADTEST_START_DELAY_SECONDS", "30"))
RETRY_DELAY = int(os.environ.get("LOADTEST_RETRY_SECONDS", "300"))
SPEEDTEST_BIN = "/usr/local/bin/speedtest"  # installed by config/install_speedtest.py
SERVER_ID = os.environ.get("SPEEDTEST_SERVER_ID", "")  # optional: pin a server

FEATURE = Gauge("ism_feature_enabled", "1 if the feature is enabled/configured, else 0", ["feature"])
FEATURE.labels("loadtest").set(int(LOADTEST_ENABLED))
DOWNLOAD_MBPS = Gauge("internet_speedtest_download_mbps", "Download throughput (Mbps)")
UPLOAD_MBPS = Gauge("internet_speedtest_upload_mbps", "Upload throughput (Mbps)")
DOWNLOAD_BYTES = Counter("internet_speedtest_download_bytes_total", "Cumulative bytes downloaded across all speedtest runs")
UPLOAD_BYTES = Counter("internet_speedtest_upload_bytes_total", "Cumulative bytes uploaded across all speedtest runs")

_BYTES_STATE = "/data/speedtest_bytes.json"  # survives restarts on the ism-data volume

def _load_bytes_state() -> tuple[float, float]:
    try:
        with open(_BYTES_STATE) as f:
            s = json.loads(f.read())
        return float(s.get("download", 0)), float(s.get("upload", 0))
    except Exception:
        return 0.0, 0.0

def _save_bytes_state(down: float, up: float) -> None:
    try:  # temp + rename: a crash mid-write must not reset the lifetime counters to 0
        with open(_BYTES_STATE + ".tmp", "w") as f:
            json.dump({"download": down, "upload": up}, f)
        os.replace(_BYTES_STATE + ".tmp", _BYTES_STATE)
    except Exception:
        pass

_persisted_down, _persisted_up = _load_bytes_state()
if _persisted_down > 0:
    DOWNLOAD_BYTES.inc(_persisted_down)
if _persisted_up > 0:
    UPLOAD_BYTES.inc(_persisted_up)
IDLE_LAT = Gauge("internet_bufferbloat_idle_latency_ms", "Idle latency before load")
DOWN_LAT = Gauge("internet_bufferbloat_down_latency_ms", "Latency during download saturation")
UP_LAT = Gauge("internet_bufferbloat_up_latency_ms", "Latency during upload saturation")
BB_GRADE = Gauge("internet_bufferbloat_grade", "Bufferbloat grade: 5=A(best) .. 1=F(worst)")
# NaN until the first successful run, so a failed run never shows up as a fake 0 Mbps / grade.
for _g in (DOWNLOAD_MBPS, UPLOAD_MBPS, IDLE_LAT, DOWN_LAT, UP_LAT, BB_GRADE):
    _g.set(math.nan)
SKIPPED = Counter("ism_loadtest_skipped_total", "Load test runs skipped because the link was busy")


def note_rtt(rtts: list[float]) -> None:
    """Called once per probe cycle with the internet targets' avg RTTs (NaN = down)."""
    ok = [r for r in rtts if not math.isnan(r)]
    if ok:
        _RTT.append(sum(ok) / len(ok))


def busy(samples, factor: float = BUSY_FACTOR, min_history: int = 5) -> tuple[bool, float, float]:
    """(is_busy, latest, baseline): latest sample vs the median of the ones before it."""
    samples = list(samples)
    if len(samples) <= min_history:
        return False, math.nan, math.nan  # too little history: never block the first run
    latest, baseline = samples[-1], statistics.median(samples[:-1])
    return latest > factor * baseline, latest, baseline


def _grade(increase_ms: float) -> int:
    """Grade from the latency increase under load, on the DSLReports/Waveform scale
    (A+ <5 ms and A <30 ms both map to A; B <60, C <200, D <400, F >=400)."""
    if increase_ms < 30:
        return 5  # A
    if increase_ms < 60:
        return 4  # B
    if increase_ms < 200:
        return 3  # C
    if increase_ms < 400:
        return 2  # D
    return 1      # F


def _run_once() -> bool:
    cmd = [SPEEDTEST_BIN, "--accept-license", "--accept-gdpr", "--format=json"]
    if SERVER_ID:
        cmd += ["--server-id", SERVER_ID]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        print(f"[loadtest] speedtest rc={proc.returncode}: {proc.stderr.strip()[:200]}", flush=True)
        return False

    d = json.loads(proc.stdout)
    down_mbps = d["download"]["bandwidth"] * 8 / 1e6   # bandwidth is bytes/sec
    up_mbps = d["upload"]["bandwidth"] * 8 / 1e6
    idle = d["ping"]["latency"]
    down_lat = d.get("download", {}).get("latency", {}).get("iqm", math.nan)
    up_lat = d.get("upload", {}).get("latency", {}).get("iqm", math.nan)

    DOWNLOAD_MBPS.set(down_mbps)
    UPLOAD_MBPS.set(up_mbps)
    dl = d["download"]["bytes"]
    ul = d["upload"]["bytes"]
    DOWNLOAD_BYTES.inc(dl)
    UPLOAD_BYTES.inc(ul)
    _save_bytes_state(DOWNLOAD_BYTES._value.get(), UPLOAD_BYTES._value.get())
    # Every value comes from this run: a missing one is NaN, never the previous run's.
    IDLE_LAT.set(idle)
    DOWN_LAT.set(down_lat)
    UP_LAT.set(up_lat)
    # The grade is the worse direction, so it needs both.
    BB_GRADE.set(math.nan if math.isnan(down_lat) or math.isnan(up_lat) else _grade(max(down_lat, up_lat) - idle))

    server = d.get("server", {})
    print(
        f"[loadtest] {down_mbps:.1f}down/{up_mbps:.1f}up Mbps | "
        f"idle {idle:.0f}ms loaded down{down_lat:.0f}/up{up_lat:.0f}ms | "
        f"{server.get('name', '?')} {server.get('location', '')}",
        flush=True,
    )
    return True


def run() -> None:
    if not LOADTEST_ENABLED:
        print("[loadtest] disabled (LOADTEST_ENABLED=false)", flush=True)
        return
    print(f"[loadtest] Ookla speedtest+bufferbloat | interval={LOADTEST_INTERVAL}s", flush=True)
    time.sleep(START_DELAY)  # don't compete with startup / first probes
    retry = False
    while True:
        ok = True
        is_busy, latest, baseline = busy(_RTT)
        if is_busy:
            SKIPPED.inc()
            print(
                f"[loadtest] skipped: link busy (latest {latest:.0f}ms > {BUSY_FACTOR:g}x baseline {baseline:.0f}ms)",
                flush=True,
            )
        else:
            try:
                ok = _run_once()
            except Exception as exc:  # noqa: BLE001 - never crash the monitor
                print(f"[loadtest] cycle failed: {exc}", flush=True)
                ok = False
        # One quick retry per cycle: a DNS blip at boot shouldn't cost 3 h, a hard failure shouldn't burn data every few minutes.
        retry = not ok and not retry
        time.sleep(RETRY_DELAY if retry else LOADTEST_INTERVAL)
