#!/usr/bin/env python3
"""
Internet health monitor.
Probes ICMP/DNS/HTTP targets and exposes Prometheus metrics on :8000/metrics.
"""
import os
import socket
import threading
import time
from urllib.parse import urlparse
from concurrent.futures import Future, ThreadPoolExecutor, wait
from concurrent.futures import TimeoutError as FuturesTimeout

import requests
from icmplib import ping as icmp_ping
from prometheus_client import Gauge, start_http_server

import analyzer
import enrich
import gateway
import loadtest
import notifier
import path
from outage_logger import OutageLog

# --------------------------------------------------------------------------- #
# Configuration (override via environment / .env)
# --------------------------------------------------------------------------- #
def _csv(name: str, default: str) -> list[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


# The gateway (GATEWAY_IP env, else the default route) is always probed first;
# PING_TARGETS lists the internet targets.
GATEWAY_IP, GATEWAY_SOURCE = gateway.GATEWAY_IP, gateway.SOURCE
PING_TARGETS = list(dict.fromkeys(([GATEWAY_IP] if GATEWAY_IP else []) + _csv("PING_TARGETS", "1.1.1.1,8.8.8.8,9.9.9.9")))
DNS_TARGETS = _csv("DNS_TARGETS", "google.com,cloudflare.com,github.com")
HTTP_TARGETS = _csv("HTTP_TARGETS", "https://www.google.com,https://1.1.1.1")

PROBE_INTERVAL = int(os.environ.get("PROBE_INTERVAL_SECONDS", "30"))
PING_COUNT = int(os.environ.get("PING_COUNT", "10"))
PING_PACKET_INTERVAL = float(os.environ.get("PING_PACKET_INTERVAL_SECONDS", "0.5"))
PING_PACKET_TIMEOUT = float(os.environ.get("PING_PACKET_TIMEOUT_SECONDS", "2"))
HTTP_TIMEOUT = float(os.environ.get("HTTP_TIMEOUT_SECONDS", "5"))
EXPORTER_PORT = 8000  # Prometheus scrapes this fixed port

# Anti-stall guarantees. A single hung probe must never freeze the whole loop
# (the failure mode that silently hid a real router reboot): every cycle has a
# hard wall-clock deadline, and a watchdog blanks the probe gauges (no data, not
# DOWN) if the loop stops completing cycles entirely; the stale heartbeat fires
# ismMonitorStalled. PROBE_DEADLINE must stay < PROBE_INTERVAL.
# Default = a ping's worst case (icmplib waits up to the timeout per packet, one
# after another) + 1 s, so a slow-but-answering target is not logged as an outage.
PROBE_DEADLINE = float(os.environ.get("PROBE_DEADLINE_SECONDS",
                                      PING_COUNT * PING_PACKET_TIMEOUT + (PING_COUNT - 1) * PING_PACKET_INTERVAL + 1))
# A healthy loop heartbeats every max(interval, deadline) seconds; allow two of those
# (min 60 s), so a long probe interval is never mistaken for a stall.
STALL_THRESHOLD = float(os.environ.get("STALL_THRESHOLD_SECONDS", max(60.0, 2 * max(PROBE_INTERVAL, PROBE_DEADLINE))))
WATCHDOG_INTERVAL = float(os.environ.get("WATCHDOG_INTERVAL_SECONDS", "5"))

# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #
_PING_LABELS = ["target", "owner", "role"]
PING_RTT_MIN = Gauge("internet_ping_rtt_min_ms", "Minimum ICMP RTT in last probe", _PING_LABELS)
PING_RTT_AVG = Gauge("internet_ping_rtt_avg_ms", "Average ICMP RTT in last probe", _PING_LABELS)
PING_RTT_MAX = Gauge("internet_ping_rtt_max_ms", "Maximum ICMP RTT in last probe", _PING_LABELS)
PING_JITTER = Gauge("internet_ping_jitter_ms", "Jitter: mean absolute difference between consecutive ICMP RTTs in last probe", _PING_LABELS)
PING_LOSS = Gauge("internet_ping_packet_loss_ratio", "Packet loss ratio 0..1 in last probe", _PING_LABELS)
TARGET_UP = Gauge("internet_up", "1 if the target responded to ping, else 0", _PING_LABELS)

PROBE_OK = Gauge("internet_probe_success", "1 if last probe succeeded, 0 if failed", _PING_LABELS)

GATEWAY_INFO = Gauge("ism_gateway_info", "Gateway probed as role=gateway and how it was found", ["ip", "source"])

DNS_LOOKUP = Gauge("internet_dns_lookup_ms", "DNS resolution time in ms", ["host", "owner", "role"])

HTTP_RESPONSE = Gauge("internet_http_response_ms", "HTTP total response time in ms", ["url", "owner", "role"])
_PROBE_GAUGES = (PING_RTT_MIN, PING_RTT_AVG, PING_RTT_MAX, PING_JITTER, PING_LOSS, TARGET_UP, PROBE_OK, DNS_LOOKUP, HTTP_RESPONSE)

# Liveness: a gauge that simply stops updating looks identical to "healthy" in
# Prometheus, so publish a heartbeat; the rules turn a stale one into DOWN.
HEARTBEAT = Gauge("internet_probe_heartbeat_unixtime", "Unix time the last probe cycle fully completed")
STALE_AFTER = Gauge("ism_probe_stale_after_seconds", "Heartbeat age after which probe data counts as stale (from the probe interval)")
STALE_AFTER.set(STALL_THRESHOLD)
loadtest.FEATURE.labels("alerts").set(int(notifier.configured()))

# Latest up/down reading per ping target, fed to the outage logger each cycle.
# Written only by the main loop: probe workers return results, never publish.
LATEST_UP: dict[str, int] = {}
LATEST_LOSS: dict[str, float] = {}  # same, loss ratio: blames internet failures on a lossy gateway
# Latest avg RTT per ping target (NaN when down), feeds the load test's busy check.
LATEST_RTT: dict[str, float] = {}
OUTAGES = OutageLog()

# Unix time of the last fully-completed cycle; a mutable holder so the watchdog
# thread sees updates from the main loop without extra locking.
_LAST_CYCLE = [0.0]


# --------------------------------------------------------------------------- #
# Publishing (main loop only). Workers return results; run_cycle publishes only
# the ones that finished inside this cycle's deadline, so a probe that outlives
# its deadline can never overwrite the DOWN that the deadline already recorded.
# --------------------------------------------------------------------------- #
_OWNER_SEEN: dict[str, str] = {}


def _owner(target: str) -> str:
    """Owner label without blocking (peek never waits for enrichment)."""
    host = (urlparse(target).hostname or target) if "://" in target else target
    owner = enrich.peek(host)
    old = _OWNER_SEEN.setdefault(target, owner)
    if old != owner:  # one-time unknown->name: drop the old series so it can't export a frozen value
        _OWNER_SEEN[target] = owner
        for gauge in _PROBE_GAUGES:
            try:
                gauge.remove(target, old, gateway.role(target))
            except KeyError:
                pass
    return owner


def _ping_label(target: str) -> tuple[str, str, str]:
    return (target, _owner(target), gateway.role(target))


def _publish_ping(target: str, host) -> None:
    """host = icmplib Host that answered, or None for down."""
    lbl = _ping_label(target)
    up = host is not None
    nan = float("nan")
    PING_LOSS.labels(*lbl).set(host.packet_loss if up else 1.0)
    PING_RTT_MIN.labels(*lbl).set(host.min_rtt if up else nan)
    PING_RTT_AVG.labels(*lbl).set(host.avg_rtt if up else nan)
    PING_RTT_MAX.labels(*lbl).set(host.max_rtt if up else nan)
    # icmplib reports jitter 0.0 below two replies: that is "unknown", not "perfectly stable".
    PING_JITTER.labels(*lbl).set(host.jitter if up and host.packets_received > 1 else nan)
    TARGET_UP.labels(*lbl).set(int(up))
    PROBE_OK.labels(*lbl).set(int(up))
    LATEST_UP[target] = int(up)
    LATEST_LOSS[target] = host.packet_loss if up else 1.0
    LATEST_RTT[target] = host.avg_rtt if up else nan


def _publish(kind: str, target: str, result) -> None:
    """result = the probe's return value, or None when it failed or missed the deadline."""
    if kind == "ping":
        _publish_ping(target, result)
    else:
        gauge = DNS_LOOKUP if kind == "dns" else HTTP_RESPONSE
        gauge.labels(target, _owner(target), gateway.role(target)).set(float("nan") if result is None else result)


# --------------------------------------------------------------------------- #
# Probes: return a result or raise; never touch metrics.
# --------------------------------------------------------------------------- #
def probe_ping(target: str):
    """ICMP-ping the target; the icmplib Host if it answered, else None."""
    host = icmp_ping(
        target,
        count=PING_COUNT,
        interval=PING_PACKET_INTERVAL,
        timeout=PING_PACKET_TIMEOUT,
        privileged=True,
    )
    return host if host.is_alive else None


def probe_dns(host: str) -> float:
    """Name lookup time in ms via the system resolver (getaddrinfo: A and AAAA, no local cache)."""
    start = time.perf_counter()
    socket.getaddrinfo(host, None)
    return (time.perf_counter() - start) * 1000.0


def probe_http(url: str) -> float:
    """Full GET time in ms: redirects and body included (resp.elapsed stops at the last response's headers)."""
    start = time.perf_counter()
    requests.get(url, timeout=HTTP_TIMEOUT).content
    return (time.perf_counter() - start) * 1000.0


# --------------------------------------------------------------------------- #
# Main loop
# --------------------------------------------------------------------------- #
_PROBES = {"ping": probe_ping, "dns": probe_dns, "http": probe_http}
# Previous cycle's job per (kind, target): a probe still running is not stacked
# again, so hung probes can never pile up and exhaust the pool.
_INFLIGHT: dict[tuple[str, str], Future] = {}


def run_cycle(pool: ThreadPoolExecutor) -> None:
    """Run one probe cycle under a hard deadline.

    Every probe is awaited only until a shared wall-clock deadline; a probe that
    blocks past it (e.g. the interface went fully down) is abandoned and its
    target marked DOWN. This guarantees the loop ALWAYS finishes, records the
    outage, and heartbeats — instead of hanging and freezing gauges at "up".
    """
    targets = [("ping", t) for t in PING_TARGETS] + [("dns", h) for h in DNS_TARGETS] + [("http", u) for u in HTTP_TARGETS]
    jobs = []
    for key in targets:
        prev = _INFLIGHT.get(key)
        stuck = prev is not None and not prev.done()
        if not stuck:
            _INFLIGHT[key] = pool.submit(_PROBES[key[0]], key[1])
        jobs.append((key, _INFLIGHT[key], stuck))

    deadline = time.monotonic() + PROBE_DEADLINE
    for (kind, target), fut, stuck in jobs:
        result = None
        if stuck:
            print(f"[monitor] probe {kind}:{target} still running from an earlier cycle -> DOWN", flush=True)
        else:
            try:
                # shortcut: a probe finishing within the main thread's wake-up lag (ms) after the deadline
                # is still accepted, by job order; snapshot done futures with wait() if that ever matters.
                result = fut.result(timeout=max(0.0, deadline - time.monotonic()))
            except FuturesTimeout:
                fut.cancel()  # drops it if it never started; a running one finishes unseen
                print(f"[monitor] probe {kind}:{target} exceeded {PROBE_DEADLINE}s deadline -> DOWN", flush=True)
            except Exception as exc:  # noqa: BLE001 - a crashed probe is a down probe
                print(f"[monitor] probe {kind}:{target} errored -> DOWN: {exc}", flush=True)
        _publish(kind, target, result)

    OUTAGES.record({t: LATEST_UP.get(t, 0) for t in PING_TARGETS}, gw_loss=LATEST_LOSS.get(OUTAGES.gateway))
    loadtest.note_rtt([LATEST_RTT.get(t, float("nan")) for t in PING_TARGETS if gateway.role(t) == "internet"])
    now = time.time()
    _LAST_CYCLE[0] = now
    HEARTBEAT.set(now)


def _watchdog_tick(now: float) -> None:
    """One liveness check. If the loop hasn't completed a cycle within
    STALL_THRESHOLD, drop every probe series so a wedged loop reads as NO DATA:
    never frozen "up", and never a fake outage (a stuck monitor says nothing
    about the network). The stale heartbeat fires ismMonitorStalled; the next
    completed cycle recreates the series."""
    last = _LAST_CYCLE[0]
    if not last:
        return
    age = now - last
    if age > STALL_THRESHOLD:
        for gauge in _PROBE_GAUGES:
            gauge.clear()
        print(f"[watchdog] STALL: {age:.0f}s since last cycle (> {STALL_THRESHOLD}s) -> probe data blanked (unknown)", flush=True)


def watchdog() -> None:
    print(f"[watchdog] liveness guard | stall_threshold={STALL_THRESHOLD}s tick={WATCHDOG_INTERVAL}s", flush=True)
    while True:
        time.sleep(WATCHDOG_INTERVAL)
        try:
            _watchdog_tick(time.time())
        except Exception as exc:  # noqa: BLE001 - the guard must outlive everything
            print(f"[watchdog] tick error: {exc}", flush=True)


def main() -> None:
    if GATEWAY_IP:
        print(f"[monitor] gateway {GATEWAY_IP} (source={GATEWAY_SOURCE}) probed as role=gateway", flush=True)
        GATEWAY_INFO.labels(GATEWAY_IP, GATEWAY_SOURCE).set(1)
        if GATEWAY_SOURCE == "auto" and os.path.exists("/.dockerenv"):
            print("[monitor] WARNING: auto-detected gateway is the Docker bridge/VM, not your router; set GATEWAY_IP", flush=True)
    else:
        print("[monitor] no gateway found (set GATEWAY_IP); local-network-vs-ISP outage split disabled", flush=True)
    print(
        f"[monitor] starting exporter on :{EXPORTER_PORT} | "
        f"interval={PROBE_INTERVAL}s deadline={PROBE_DEADLINE}s | ping_targets={PING_TARGETS}",
        flush=True,
    )
    start_http_server(EXPORTER_PORT)
    # Seed the heartbeat so the watchdog doesn't trip during startup.
    _LAST_CYCLE[0] = time.time()
    HEARTBEAT.set(_LAST_CYCLE[0])
    threading.Thread(target=analyzer.run, name="analyzer", daemon=True).start()
    threading.Thread(target=path.run, name="path", daemon=True).start()
    threading.Thread(target=loadtest.run, name="loadtest", daemon=True).start()
    threading.Thread(target=watchdog, name="watchdog", daemon=True).start()
    with ThreadPoolExecutor(max_workers=32) as pool:
        # Resolve owner labels up front (bounded, so the watchdog never trips):
        # slow rDNS/ipinfo inside the first cycle used to blow its deadline and
        # mark every target DOWN at startup.
        warm = [pool.submit(enrich.meta, t) for t in PING_TARGETS + DNS_TARGETS]
        warm += [pool.submit(enrich.url_owner, u) for u in HTTP_TARGETS]
        wait(warm, timeout=PROBE_DEADLINE)
        while True:
            start = time.perf_counter()
            try:
                run_cycle(pool)
            except Exception as exc:  # noqa: BLE001 - a cycle must never kill the loop
                print(f"[monitor] cycle error (loop continues, watchdog covers): {exc}", flush=True)
            time.sleep(max(0.0, PROBE_INTERVAL - (time.perf_counter() - start)))


if __name__ == "__main__":
    main()
