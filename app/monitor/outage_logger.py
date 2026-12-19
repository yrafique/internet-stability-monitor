"""Tracks up/down transitions per target and per scope, appending outage events to a JSONL log.

Two kinds of tracked keys:
  - per target (each ping target, plus the "internet" pseudo-target = every
    non-gateway target down); events carry "target";
  - per scope; events carry "scope":
      lan      - the gateway (router) is unreachable, or every internet target is
                 down while the gateway loses >= GW_IMPAIRED_LOSS of its pings,
      internet - every internet target is down while the gateway answers well.

A key is declared down only after OUTAGE_FAIL_THRESHOLD consecutive failed
probes (debounce); the recorded start is the first failed probe. One good probe
ends it. While the gateway is down only the gateway and the lan scope are
judged: a dead gateway is a LAN outage, never an internet one, so every
internet key holds its state (an ISP outage already open stays one outage),
except that an internet target that answers counts as up: its replies prove the
internet path works whatever the gateway's own ping says.
An outage still open in the log at startup (monitor restarted) is closed at the
log's last heartbeat (file mtime, touched every cycle while an outage is open)
and marked "interrupted", without a RESTORED alert: monitor downtime is not
outage time.
Timestamps are stored as UTC epoch plus ISO-8601 with offset; TZ only changes how times are displayed in logs and alerts.
"""
import json
import os
import threading
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import enrich
import gateway
import notifier
from prometheus_client import Counter, Gauge

LOG_PATH = "/data/outages.jsonl"  # on the ism-data volume
FAIL_THRESHOLD = max(1, int(os.environ.get("OUTAGE_FAIL_THRESHOLD", "3")))
# Gateway loss ratio from which an internet failure is blamed on the local network.
GW_IMPAIRED_LOSS = 0.5
ALERT_TARGETS = {
    t.strip() for t in os.environ.get("ALERT_TARGETS", "internet").split(",") if t.strip()
}
try:
    ALERT_TZ = ZoneInfo(os.environ.get("TZ") or "UTC")
except Exception:  # noqa: BLE001 - bad/missing tz falls back to UTC
    ALERT_TZ = timezone.utc

SCOPES = ("lan", "internet")
_TLABELS = ["target", "owner", "role"]

OUTAGES_TOTAL = Counter("internet_outages_total", "Completed outages observed", _TLABELS)
SCOPE_ACTIVE = Gauge("ism_outage_active", "1 while an outage of this scope is open", ["scope"])
SCOPE_TOTAL = Counter("ism_outages_total", "Completed outages per scope", ["scope"])
SCOPE_LAST = Gauge(
    "ism_outage_last_duration_seconds", "Duration of the most recent completed outage per scope", ["scope"]
)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def _clock(ts: float) -> str:
    """Human local time like '14:03:21' in the configured display timezone."""
    return datetime.fromtimestamp(ts, tz=ALERT_TZ).strftime("%H:%M:%S")


def _human(seconds: float) -> str:
    """Format a duration like '2m 14s' or '1h 03m'."""
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60:02d}s"
    return f"{seconds // 3600}h {(seconds % 3600) // 60:02d}m"


def _label(target: str) -> str:
    return "Internet (all providers)" if target == "internet" else target


def _notify(text: str) -> None:
    """Fire a WhatsApp alert without blocking the probe loop."""
    threading.Thread(target=notifier.send_whatsapp, args=(text,), daemon=True).start()


def _key(event: dict) -> tuple[str, str]:
    return ("scope", event["scope"]) if "scope" in event else ("target", event["target"])


class OutageLog:
    """Debounced detector turning per-cycle up/down readings into outage events."""

    def __init__(self, path: str = LOG_PATH, threshold: int = FAIL_THRESHOLD, gateway_ip: str | None = None):
        self.path = path
        self.threshold = threshold
        self.gateway = gateway.GATEWAY_IP if gateway_ip is None else gateway_ip
        self._fails: dict[tuple[str, str], int] = {}
        self._first_fail: dict[tuple[str, str], float] = {}
        self._down_since: dict[tuple[str, str], float] = {}
        self._lock = threading.Lock()
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        last = self._resume()
        for scope in SCOPES:
            SCOPE_ACTIVE.labels(scope).set(1 if ("scope", scope) in self._down_since else 0)
            SCOPE_TOTAL.labels(scope)
            SCOPE_LAST.labels(scope).set(last.get(scope, 0))

    def _resume(self) -> dict[str, float]:
        """Close outages whose start has no matching end in the log (monitor restarted mid-outage).

        Returns the last completed duration per scope, so "Last Outage Duration"
        survives a restart instead of dropping to 0."""
        open_: dict[tuple[str, str], float] = {}
        last: dict[str, float] = {}
        try:
            with open(self.path) as fh:
                for line in fh:
                    try:
                        ev = json.loads(line)
                        if ev["event"] == "outage_start":
                            open_[_key(ev)] = float(ev["start"])
                        elif ev["event"] == "outage_end":
                            open_.pop(_key(ev), None)
                            if "scope" in ev:
                                last[ev["scope"]] = float(ev["duration_seconds"])
                    except (ValueError, KeyError, TypeError):
                        continue  # skip a malformed line, keep the rest
            seen = os.path.getmtime(self.path)  # last heartbeat/write before the restart
        except OSError:
            return last
        for key, start in open_.items():
            self._down_since[key] = start
            self._up(key, max(start, seen), interrupted=True)
            if key[0] == "scope":
                last[key[1]] = max(start, seen) - start
        return last

    def _write(self, event: dict) -> None:
        line = json.dumps(event)
        print(f"[outage] {_clock(time.time())} {line}", flush=True)
        try:
            with open(self.path, "ab+") as fh:
                # A crash can leave a final line without its newline; start on a fresh
                # line so this event is not glued onto (and skipped with) that fragment.
                if fh.seek(0, os.SEEK_END):
                    fh.seek(-1, os.SEEK_END)
                    if fh.read(1) != b"\n":
                        line = "\n" + line
                fh.write((line + "\n").encode())
        except OSError as exc:
            print(f"[outage] log write failed: {exc}", flush=True)

    def _tlabels(self, target: str) -> tuple[str, str, str]:
        if target == "internet":
            return (target, "All", "internet")
        return (target, enrich.peek(target), "gateway" if target == self.gateway else "internet")

    def _down(self, key: tuple[str, str], now: float) -> None:
        self._fails[key] = self._fails.get(key, 0) + 1
        self._first_fail.setdefault(key, now)
        if key not in self._down_since and self._fails[key] >= self.threshold:
            start = self._first_fail[key]
            self._down_since[key] = start
            kind, name = key
            self._write({"event": "outage_start", kind: name, "start": start, "start_iso": _iso(start)})
            if kind == "target" and name in ALERT_TARGETS:
                _notify(f"🔴 {_label(name)} DOWN at {_clock(start)}")

    def _up(self, key: tuple[str, str], now: float, interrupted: bool = False) -> None:
        self._fails.pop(key, None)
        self._first_fail.pop(key, None)
        start = self._down_since.pop(key, None)
        if start is None:
            return
        kind, name = key
        duration = now - start
        if kind == "scope":
            SCOPE_TOTAL.labels(name).inc()
            SCOPE_LAST.labels(name).set(duration)
        else:
            OUTAGES_TOTAL.labels(*self._tlabels(name)).inc()
        event = {
            "event": "outage_end",
            kind: name,
            "start": start,
            "end": now,
            "duration_seconds": round(duration, 1),
            "start_iso": _iso(start),
            "end_iso": _iso(now),
        }
        if interrupted:
            event["interrupted"] = True  # end = monitor's last sign of life, not a seen recovery
        self._write(event)
        if kind == "target" and name in ALERT_TARGETS and not interrupted:
            _notify(
                f"🟢 {_label(name)} RESTORED at {_clock(now)} "
                f"— was down {_human(duration)} (since {_clock(start)})"
            )

    def record(self, states: dict[str, int], now: float | None = None, gw_loss: float | None = None) -> None:
        """Feed this cycle's {target: up(1/0)} readings and the gateway's packet loss
        ratio (0..1, this cycle); emit transition events."""
        if not states:
            return
        now = time.time() if now is None else now
        gw = self.gateway
        inet = [v for t, v in states.items() if t != gw] or list(states.values())
        inet_down = not any(inet)
        gw_down = gw in states and not states[gw]
        # A gateway answering under half its pings can't tell us the internet is down.
        gw_impaired = gw in states and gw_loss is not None and gw_loss >= GW_IMPAIRED_LOSS

        if gw_down or (gw_impaired and inet_down):
            # Dead (or impaired, with internet failing) gateway = LAN outage. The internet
            # can't be seen through it, so internet keys hold their state: nothing new
            # opens, an open one stays open. The gateway target itself is down only when
            # it answered nothing.
            readings = {("target", gw): not gw_down, ("scope", "lan"): False}
            # That covers failures only: a public target answering proves the internet works.
            readings.update({("target", t): True for t, v in states.items() if v and t != gw})
            if not inet_down:
                readings[("target", "internet")] = readings[("scope", "internet")] = True
        else:
            readings = {("target", t): bool(v) for t, v in states.items()}
            readings[("target", "internet")] = readings[("scope", "internet")] = not inet_down
            if gw in states:
                readings[("scope", "lan")] = True

        with self._lock:
            for key, up in readings.items():
                (self._up if up else self._down)(key, now)
                if key[0] == "scope":
                    SCOPE_ACTIVE.labels(key[1]).set(0 if self._down_since.get(key) is None else 1)
            if self._down_since:
                try:
                    os.utime(self.path, (now, now))  # heartbeat for _resume after a restart
                except OSError:
                    pass
