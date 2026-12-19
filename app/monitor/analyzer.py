"""Background thread that builds hour-of-week latency baselines from Prometheus history."""
import math
import os
import statistics
import time
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests
from prometheus_client import Gauge

PROM_URL = "http://localhost:9090"  # Prometheus runs in the same container
WINDOW_DAYS = int(os.environ.get("SEASONAL_WINDOW_DAYS", "14"))
REFRESH_SECONDS = int(os.environ.get("SEASONAL_REFRESH_SECONDS", "600"))
MIN_SAMPLES = int(os.environ.get("SEASONAL_MIN_SAMPLES", "12"))
STEP_SECONDS = int(os.environ.get("SEASONAL_STEP_SECONDS", "300"))
try:  # buckets follow local time, so "Monday 18:00" stays the evening peak across DST
    LOCAL_TZ = ZoneInfo(os.environ.get("TZ") or "UTC")
except Exception:  # noqa: BLE001 - bad/missing tz falls back to UTC
    LOCAL_TZ = timezone.utc

SEASONAL_EXPECTED = Gauge(
    "internet_latency_seasonal_expected_ms",
    "Median latency for the current hour-of-week from historical baseline",
    ["target"],
)
SEASONAL_SAMPLES = Gauge(
    "internet_latency_seasonal_samples",
    "Historical samples backing the current hour-of-week expectation",
    ["target"],
)
WEEKS_COVERED = Gauge(
    "ism_seasonal_weeks_covered",
    "Previous weeks with data in the current hour-of-week; 0 while earlier weeks hold fewer than "
    "SEASONAL_MIN_SAMPLES samples of it (expectation is not seasonal yet)",
    ["target"],
)


def _bucket(ts: float) -> tuple[int, int]:
    """Return the (weekday, hour) bucket of a unix timestamp in the TZ setting."""
    dt = datetime.fromtimestamp(ts, tz=LOCAL_TZ)
    return dt.weekday(), dt.hour


def weeks_covered(timestamps: list[float], now: float) -> int:
    """Distinct previous weeks among same-hour-of-week sample times (the current hour is week 0)."""
    return len({round((now - ts) / 604800) for ts in timestamps} - {0})


def _fetch_history(now: float) -> tuple[dict[str, dict[tuple[int, int], list[float]]], dict[str, list[float]]]:
    """Query latency range data: target -> bucket -> values, and target -> times in the current bucket."""
    resp = requests.get(
        f"{PROM_URL}/api/v1/query_range",
        params={
            "query": "internet_ping_rtt_avg_ms",
            "start": now - WINDOW_DAYS * 86400,
            "end": now,
            "step": STEP_SECONDS,
        },
        timeout=30,
    )
    resp.raise_for_status()
    series = resp.json()["data"]["result"]

    grouped: dict[str, dict[tuple[int, int], list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )
    current_times: dict[str, list[float]] = defaultdict(list)
    current = _bucket(now)
    for s in series:
        target = s["metric"].get("target", "unknown")
        buckets = grouped[target]  # listed even with no usable sample, so its old values get cleared
        for ts, val in s["values"]:
            try:
                v = float(val)
            except (TypeError, ValueError):
                continue
            if not math.isnan(v):  # down probes export NaN; it would poison the median
                bucket = _bucket(float(ts))
                if bucket == current:
                    current_times[target].append(float(ts))
                    # Today's samples of this bucket are the live hour (or its autumn DST repeat):
                    # they are what the baseline is compared against, not an earlier week.
                    if now - float(ts) < 86400:
                        continue
                buckets[bucket].append(v)
    return grouped, current_times


def _update_once() -> None:
    now = time.time()
    grouped, current_times = _fetch_history(now)
    current_bucket = _bucket(now)

    for target, buckets in grouped.items():
        samples = pick_samples(buckets, current_bucket)
        SEASONAL_SAMPLES.labels(target).set(len(samples))
        # The sample count above may come from the hour-of-day or whole-window fallback;
        # this is the actual evidence that the same hour in earlier weeks was seen.
        # 0 when the expectation fell back: the rules label anything >= 1 as "seasonal".
        seasonal = len(buckets.get(current_bucket, [])) >= MIN_SAMPLES
        WEEKS_COVERED.labels(target).set(weeks_covered(current_times.get(target, []), now) if seasonal else 0)
        if len(samples) >= MIN_SAMPLES:
            SEASONAL_EXPECTED.labels(target).set(statistics.median(samples))
        else:
            # Too little history even overall: drop the series instead of leaving a stale value.
            try:
                SEASONAL_EXPECTED.remove(target)
            except KeyError:
                pass


def pick_samples(buckets: dict, current: tuple[int, int]) -> list[float]:
    """Most specific baseline with enough samples: same hour-of-week, else same
    hour-of-day on any weekday, else the whole window (so a fresh install gets
    a baseline within MIN_SAMPLES steps instead of only after a full week)."""
    hour_of_week = buckets.get(current, [])
    if len(hour_of_week) >= MIN_SAMPLES:
        return hour_of_week
    hour_of_day = [v for (_, h), vals in buckets.items() if h == current[1] for v in vals]
    if len(hour_of_day) >= MIN_SAMPLES:
        return hour_of_day
    return [v for vals in buckets.values() for v in vals]


def run() -> None:
    """Analyzer loop. Never raises out — a bad cycle just retries next time."""
    print(
        f"[analyzer] seasonal baseline | window={WINDOW_DAYS}d "
        f"refresh={REFRESH_SECONDS}s min_samples={MIN_SAMPLES}",
        flush=True,
    )
    while True:
        try:
            _update_once()
            delay = REFRESH_SECONDS
        except Exception as exc:  # noqa: BLE001 - keep the thread alive
            delay = min(REFRESH_SECONDS, 30)
            print(f"[analyzer] cycle failed, retry in {delay}s: {exc}", flush=True)
        time.sleep(delay)
