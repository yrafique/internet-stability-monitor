import hmac
import ipaddress
import json
import math
import os
import re
import secrets
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, render_template, request

import envfile

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
TOKEN = secrets.token_urlsafe(32)  # per process; embedded in the page, required on every POST
MASK = "********"                   # shown instead of a stored secret; sending it back means "unchanged"
_lock = threading.Lock()

ENV_PATH = envfile.ENV_PATH
PROM_URL = "http://127.0.0.1:9090"  # the container's own Prometheus
STARTED = time.time()

SCHEMA = [
    {
        "id": "targets",
        "title": "What to test",
        "about": "The router and the internet addresses every probe cycle checks.",
        "settings": [
            {"key": "GATEWAY_IP", "default": "",    "label": "Router IP address", "type": "ip",
             "hint": "Set it on every platform: inside Docker, auto-detect only finds Docker's own bridge, so blank means no "
                     "local-network-or-ISP verdict. Private address only, e.g. 192.168.1.1.",
             "restart": ["monitor", "lanscan"]},  # lanscan derives its subnet from it when LAN_SUBNET is blank
            {"key": "LAN_SUBNET", "default": "",    "label": "Network scan range", "type": "cidr",
             "hint": "The range the device scanner sweeps, e.g. 192.168.1.0/24. Private ranges from /20 to /30 only. "
                     "Blank = the router's /24. Scan only networks you own.",
             "restart": ["lanscan"]},
            {"key": "PING_TARGETS", "default": "1.1.1.1,8.8.8.8,9.9.9.9",  "label": "Ping targets",  "type": "tags", "item": "host",
             "hint": "Internet IPs or hostnames, separated by commas. The router is always pinged as well.",
             "restart": ["monitor"]},
            {"key": "DNS_TARGETS", "default": "google.com,cloudflare.com,github.com",   "label": "DNS targets",   "type": "tags", "item": "host",
             "hint": "Domains whose lookup time and success are measured, separated by commas.",
             "restart": ["monitor"]},
            {"key": "HTTP_TARGETS", "default": "https://www.google.com,https://1.1.1.1",  "label": "Web targets",  "type": "tags", "item": "url",
             "hint": "Full http:// or https:// URLs checked for reachability and response time, separated by commas.",
             "restart": ["monitor"]},
            {"key": "PATH_TARGETS", "default": "8.8.8.8",  "label": "Route targets",  "type": "tags", "item": "host",
             "hint": "Addresses traced hop by hop to show where along the route delay or loss starts. Usually one.",
             "restart": ["monitor"]},
        ],
    },
    {
        "id": "timing",
        "title": "How often",
        "about": "A probe cycle must finish inside the probe interval; Save explains the limit if it would not.",
        "settings": [
            {"key": "PROBE_INTERVAL_SECONDS", "default": "30",       "label": "Probe interval",       "type": "number", "unit": "s",  "min": 5,   "max": 300, "restart": ["monitor"]},
            {"key": "OUTAGE_FAIL_THRESHOLD", "default": "3",        "label": "Failed probes before an outage", "type": "number", "unit": "", "min": 1, "max": 10, "restart": ["monitor"]},
            {"key": "PING_COUNT", "default": "10",                   "label": "Pings per probe",       "type": "number", "unit": "",   "min": 1,   "max": 50,  "restart": ["monitor"]},
            {"key": "PING_PACKET_INTERVAL_SECONDS", "default": "0.5", "label": "Time between pings",  "type": "number", "unit": "s",  "min": 0.1, "max": 2,   "step": "0.1", "restart": ["monitor"]},
            {"key": "PING_PACKET_TIMEOUT_SECONDS", "default": "2",  "label": "Ping timeout",   "type": "number", "unit": "s",  "min": 0.5, "max": 10,  "step": "0.5", "restart": ["monitor"]},
            {"key": "HTTP_TIMEOUT_SECONDS", "default": "5",         "label": "Web check timeout",          "type": "number", "unit": "s",  "min": 1,   "max": 30,  "restart": ["monitor"]},
            {"key": "PATH_INTERVAL_SECONDS", "default": "600",        "label": "Route trace interval",   "type": "number", "unit": "s",  "min": 10,  "max": 600, "restart": ["monitor"]},
            {"key": "PATH_COUNT", "default": "3",                   "label": "Route trace packets per hop",  "type": "number", "unit": "",   "min": 1,   "max": 20,  "restart": ["monitor"]},
        ],
    },
    {
        "id": "speedtest",
        "title": "Speed test",
        "about": "Measures download, upload and latency under load. It uses real data on every run.",
        "settings": [
            {"key": "LOADTEST_ENABLED", "default": "true",          "label": "Run speed tests",    "type": "toggle",
             "hint": "Turn off on metered links. Data use scales with line speed: about 90 MB per run at 50/25 Mbps, gigabytes on gigabit.",
             "restart": ["monitor"]},
            {"key": "LOADTEST_INTERVAL_SECONDS", "default": "10800", "label": "Time between speed tests",   "type": "number", "unit": "s", "min": 300, "max": 86400, "restart": ["monitor"]},
            {"key": "LOADTEST_START_DELAY_SECONDS", "default": "30", "label": "Delay after start",       "type": "number", "unit": "s", "min": 0,   "max": 300,   "restart": ["monitor"]},
            {"key": "SPEEDTEST_SERVER_ID", "default": "",       "label": "Ookla server ID",  "type": "text", "pattern": r"\d{0,9}",
             "error": "use digits only (up to 9), or leave it blank",
             "hint": "Leave blank to let Ookla pick the nearest server.",
             "restart": ["monitor"]},
        ],
    },
    {
        "id": "seasonal",
        "title": "Normal range",
        "about": "Learns what latency is normal for each hour of the week, so the dashboard can show when now is unusual.",
        "settings": [
            {"key": "SEASONAL_WINDOW_DAYS", "default": "14",    "label": "History used",   "type": "number", "unit": "days", "min": 3,  "max": 90,   "restart": ["monitor"]},
            {"key": "SEASONAL_MIN_SAMPLES", "default": "12",    "label": "Samples needed",       "type": "number", "unit": "",     "min": 3,  "max": 50,   "restart": ["monitor"],
             "hint": "Samples of an hour-of-week slot needed before its normal range is shown."},
            {"key": "SEASONAL_REFRESH_SECONDS", "default": "600","label": "Recalculate every",  "type": "number", "unit": "s",    "min": 60, "max": 3600, "restart": ["monitor"]},
            {"key": "SEASONAL_STEP_SECONDS", "default": "300",   "label": "History resolution",      "type": "number", "unit": "s",    "min": 60, "max": 600,  "restart": ["monitor"]},
        ],
    },
    {
        "id": "alerts",
        "title": "Alerts",
        "about": "A WhatsApp message when an outage starts and when it ends.",
        "settings": [
            {"key": "ALERTS_ENABLED", "default": "false",    "label": "Send WhatsApp alerts",  "type": "toggle",
             "restart": ["monitor"]},
            {"key": "ALERT_TARGETS", "default": "internet",     "label": "Alert on",  "type": "tags", "item": "any",
             "hint": "Targets whose outage sends an alert, separated by commas. internet = every internet target is down.",
             "restart": ["monitor"]},
            {"key": "TZ", "default": "UTC",                "label": "Time zone", "type": "tz",
             "hint": "IANA name such as America/Toronto. Used for log and alert times and the hour-of-week baseline; data is stored in UTC.",
             "restart": ["monitor"]},
            {"key": "WHATSAPP_PROVIDER", "default": "callmebot", "label": "WhatsApp service","type": "select",
             "options": ["callmebot", "twilio"], "names": {"callmebot": "CallMeBot", "twilio": "Twilio"},
             "hint": "Twilio reads its four TWILIO_* values from the .env file (see .env.example); they are not editable here.",
             "restart": ["monitor"]},
            {"key": "CALLMEBOT_PHONE", "default": "",   "label": "CallMeBot phone number",  "type": "password", "pattern": r"\d{6,15}|",
             "error": "use 6 to 15 digits in international format without + or spaces, e.g. 14155551234",
             "hint": "International format without +, e.g. 14155551234.",
             "restart": ["monitor"]},
            {"key": "CALLMEBOT_APIKEY", "default": "",  "label": "CallMeBot API key","type": "password", "pattern": r"[A-Za-z0-9_.-]{0,64}",
             "error": "use up to 64 letters, digits, dots, dashes or underscores",
             "restart": ["monitor"]},
        ],
    },
    {
        "id": "router",
        "title": "Router device list",
        "about": "Optional. Reads the router's own list of devices (names, MACs, WiFi band) once per network scan, at most "
                 "every 5 minutes. Read-only: it never "
                 "changes anything on the router.",
        "settings": [
            {"key": "ROUTER_URL", "default": "", "label": "Router address", "type": "router_url",
             "hint": "e.g. https://192.168.1.1. With a password set, the scanner logs in, reads the device list and logs out.",
             "restart": ["lanscan"]},
            {"key": "ROUTER_TYPE", "default": "huawei_hilink", "label": "Router type", "type": "select",
             "options": ["huawei_hilink"], "names": {"huawei_hilink": "Huawei HiLink"}, "hint": "Huawei HiLink routers (web API) are the only type so far.",
             "restart": ["lanscan"]},
            {"key": "ROUTER_USER", "default": "admin", "label": "Router user name", "type": "text", "pattern": r"[A-Za-z0-9_.@-]{0,32}",
             "error": "use up to 32 letters, digits, dots, dashes, underscores or @",
             "restart": ["lanscan"]},
            {"key": "ROUTER_PASSWORD", "default": "", "label": "Router password", "type": "password",
             "hint": "The router admin password, stored in plain text in .env and never shown here. After one refused login the "
                     "scanner stops trying, so the router cannot lock its admin account: to retry the same password, Remove it, "
                     "save, then enter it again. Changing the address, type or user needs the password typed again in the same save.",
             "restart": ["lanscan"]},
        ],
    },
    {
        "id": "misc",
        "title": "Advanced",
        "settings": [
            {"key": "ENRICH", "default": "true", "label": "Name the owners of IP addresses", "type": "toggle",
             "hint": "Labels IPs (Google, Cloudflare and so on) by reverse DNS, then ipinfo.io for public IPs no built-in rule matches.",
             "restart": ["monitor"]},
        ],
    },
]


SETTINGS = {s["key"]: s for sec in SCHEMA for s in sec["settings"]}
SECRETS = {k for k, s in SETTINGS.items() if s["type"] == "password"}
PROGRAMS = {"monitor", "lanscan", "prometheus", "grafana"}
_RFC1918 = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
_HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._:-]{0,251}[A-Za-z0-9])?")  # first char alnum: never an option flag


def _private(net) -> bool:
    return net.version == 4 and any(net.subnet_of(p) for p in _RFC1918)


def check_ip(v: str) -> str:
    ip = ipaddress.ip_address(v)  # ValueError text is shown to the user
    if not _private(ipaddress.ip_network(ip)):
        raise ValueError("must be a private address (10.x, 172.16-31.x or 192.168.x)")
    return str(ip)


def check_cidr(v: str) -> str:
    # Same rule as lanscan.resolve_subnet: a wrong value must never make the scanner sweep outside the LAN.
    net = ipaddress.ip_network(v, strict=False)
    if not _private(net):
        raise ValueError("must be a private range (10.x, 172.16-31.x or 192.168.x)")
    if not 20 <= net.prefixlen <= 30:
        raise ValueError("prefix length must be between /20 and /30")
    return str(net)


def check_router_url(v: str) -> str:
    u = urlsplit(v)
    if u.scheme not in ("http", "https") or u.username or u.password or u.path not in ("", "/") or u.query or u.fragment:
        raise ValueError("use http:// or https:// and the router's IP address only, e.g. https://192.168.1.1")
    u.port  # raises ValueError for a port that is not a number
    check_ip(u.hostname or "")
    return f"{u.scheme}://{u.netloc}"


def check_tz(v: str) -> str:
    try:
        ZoneInfo(v)
    except Exception:
        raise ValueError("unknown timezone (use an IANA name such as Europe/Berlin)") from None
    return v


def _is_host(v: str) -> bool:
    return bool(_HOST.fullmatch(v))


def _is_url(v: str) -> bool:
    try:
        u = urlsplit(v)
        return u.scheme in ("http", "https") and bool(u.hostname) and "@" not in u.netloc and len(v) <= 2048 and v.isprintable() and " " not in v
    except ValueError:
        return False


_ITEM = {"host": _is_host, "url": _is_url, "any": lambda v: _is_host(v) or _is_url(v)}
_CHECK = {"ip": check_ip, "cidr": check_cidr, "tz": check_tz, "router_url": check_router_url}
ROUTER_TARGET = ("ROUTER_URL", "ROUTER_TYPE", "ROUTER_USER")  # where the stored router password would be sent
MAX_TAGS = 20


def read_env() -> dict[str, str]:
    try:
        return envfile.read(ENV_PATH)
    except OSError as exc:  # unreadable or a directory (missing bind-mount source): show defaults, saving will report it
        app.logger.error("cannot read %s: %s", ENV_PATH, exc)
        return {}


def write_env(updates: dict[str, str]) -> None:
    envfile.write(updates, ENV_PATH)


def effective(env: dict[str, str]) -> dict[str, str]:
    """What each program actually runs with: the .env value, else (unset or blank) the program's default."""
    return {k: env.get(k) or s["default"] for k, s in SETTINGS.items()}


def validate(updates: dict, env: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """(changed settings, errors). Only schema keys; values checked per type, then the timing budget."""
    errors, changed = [], {}
    if not isinstance(updates, dict):
        return {}, ["settings must be an object"]
    current = effective(env)
    for key, raw in updates.items():
        spec = SETTINGS.get(key)
        if spec is None:
            errors.append(f"{str(key)[:40]}: not an editable setting")
            continue
        label, kind = spec["label"], spec["type"]
        val = str(raw).strip()
        if kind == "password" and val == MASK:
            continue  # the page shows the mask, never the stored secret: unchanged
        if envfile.bad_value(val):
            errors.append(f"{label}: single quotes, line breaks and control characters are not allowed")
            continue
        if kind == "number":
            try:
                num = float(val)
            except ValueError:
                errors.append(f"{label}: a number is required")
                continue
            if not math.isfinite(num):
                errors.append(f"{label}: a number is required")
                continue
            if "step" not in spec and num != int(num):
                errors.append(f"{label}: a whole number is required")
                continue
            if not spec["min"] <= num <= spec["max"]:
                errors.append(f"{label}: must be between {spec['min']} and {spec['max']}")
                continue
            val = str(int(num)) if "step" not in spec else f"{num:g}"
        elif kind == "toggle":
            if val.lower() not in ("true", "false"):
                errors.append(f"{label}: true or false")
                continue
            val = val.lower()
        elif kind == "select":
            if val not in spec["options"]:
                errors.append(f"{label}: one of {', '.join(spec['options'])}")
                continue
        elif kind == "tags":
            items = [t.strip() for t in val.split(",") if t.strip()]
            if len(items) > MAX_TAGS or not all(_ITEM[spec["item"]](t) for t in items):
                errors.append(f"{label}: up to {MAX_TAGS} valid {'URLs (http/https)' if spec['item'] == 'url' else 'hostnames or IPs'}, separated by commas")
                continue
            val = ",".join(items)
        elif kind in _CHECK:
            if val:
                try:
                    val = _CHECK[kind](val)
                except ValueError as exc:
                    errors.append(f"{label}: {exc}")
                    continue
        elif "pattern" in spec and not re.fullmatch(spec["pattern"], val):
            errors.append(f"{label}: {spec.get('error', 'invalid format')}")
            continue
        if val != current[key]:
            changed[key] = val
    # The page has no login: whoever does not know the stored router password must not point it at another address.
    if env.get("ROUTER_PASSWORD") and any(k in changed for k in ROUTER_TARGET) and \
            str(updates.get("ROUTER_PASSWORD", MASK)).strip() == MASK:
        errors.append("Router address, type or user changed: type the router password again in the same save "
                      "(a stored password is never sent to a new address without it).")
    if not errors:
        try:
            errors = timing_errors({**current, **changed}, env)
        except ValueError:
            errors = ["A timing value in .env is not a number; fix or clear it there first."]
    return changed, errors


def timing_errors(v: dict[str, str], env: dict[str, str]) -> list[str]:
    """A probe cycle must finish inside its interval, or every cycle overruns and data goes stale."""
    count, gap = int(v["PING_COUNT"]), float(v["PING_PACKET_INTERVAL_SECONDS"])
    # Same worst case monitor.py uses for its cycle deadline (pings wait the timeout one after another).
    deadline = float(env.get("PROBE_DEADLINE_SECONDS") or count * float(v["PING_PACKET_TIMEOUT_SECONDS"]) + (count - 1) * gap + 1)
    errors = []
    if deadline >= int(v["PROBE_INTERVAL_SECONDS"]):
        errors.append(f"Probe timing: a cycle can take {deadline:g}s (pings x timeout + gaps), which must be under the "
                      f"probe interval ({v['PROBE_INTERVAL_SECONDS']}s). Lower pings/timeout or raise the interval.")
    if float(v["HTTP_TIMEOUT_SECONDS"]) >= deadline:
        errors.append(f"HTTP timeout ({v['HTTP_TIMEOUT_SECONDS']}s) must be under the {deadline:g}s probe deadline.")
    return errors


def restarts_for(changed: dict[str, str]) -> list[str]:
    return sorted({p for k in changed for p in SETTINGS[k].get("restart", [])})


SUPERVISOR_LINE = re.compile(r"^(\S+)\s+(RUNNING|STARTING|STOPPED|STOPPING|BACKOFF|EXITED|FATAL|UNKNOWN)\b")


def _supervisorctl(*args: str) -> str:
    try:
        r = subprocess.run(["supervisorctl", *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"supervisorctl failed: {type(exc).__name__}"
    return r.stdout + r.stderr


def get_status() -> dict[str, str]:
    """supervisord program name -> running / stopped / ..."""
    status: dict[str, str] = {}
    # _supervisorctl merges stderr, so Python warnings can sit among the lines: keep only "<name> <STATE>" lines.
    for line in _supervisorctl("status").splitlines():
        m = SUPERVISOR_LINE.match(line)
        if m:
            status[m[1]] = "running" if m[2] == "RUNNING" else m[2].lower()
    return status


def restart_programs(names: list[str]) -> dict[str, str]:
    results: dict[str, str] = {}
    for name in names:  # list argv, no shell; callers pass names from PROGRAMS only
        out = _supervisorctl("restart", name).strip()
        results[name] = "restarted" if f"{name}: started" in out else f"error: {out[:200]}"
    return results


def host_ok(host: str) -> bool:
    """Reject DNS-rebinding: the Host must be an IP literal, localhost, or a LAN-style name (no dots, .local, .lan)."""
    try:
        name = (urlsplit("//" + host).hostname or "").lower()
    except ValueError:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return bool(name) and ("." not in name or name.endswith((".local", ".lan", ".home.arpa", ".localhost")))


def _deny(code: int, msg: str):
    return jsonify({"ok": False, "errors": [msg]}), code


@app.before_request
def guard():
    if not host_ok(request.host):
        return _deny(400, "Unexpected Host header. Open the page by IP address, localhost or a .local name.")
    if request.method == "POST":
        origin = request.headers.get("Origin")
        if origin and urlsplit(origin).netloc != request.host:
            return _deny(403, "Cross-origin request refused.")
        if not hmac.compare_digest(request.headers.get("X-CSRF-Token", ""), TOKEN):
            return _deny(403, "Missing or stale security token. Reload the page and try again.")
        if not request.is_json:
            return _deny(415, "JSON body required.")


@app.after_request
def harden(resp):
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'unsafe-inline'; "  # WebKit styles <select> inline
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    )
    return resp


@app.route("/")
def home():
    return render_template("home.html")


@app.route("/settings")
def index():
    env = effective(read_env())
    for k in SECRETS:  # a stored secret never reaches the page
        if env[k]:
            env[k] = MASK
    return render_template("settings.html", schema=SCHEMA, env=env, status=get_status(), token=TOKEN)


# --- homepage status: read-only, from Prometheus (series defined in config/prometheus/rules.yml and app/monitor) ---
# Each value is one scalar/vector query; a failure of any of them becomes None ("unknown"), never an exception.
_FRESH = "internet:monitor:fresh"
_Q = {
    "fresh": f"max({_FRESH})",
    "local": "max(internet:local_outage)",                 # 1 = gateway down / impaired
    "fault": "max(ism:fault_domain)",                      # 0 ok, 1 ISP, 2 WiFi/LAN, 3 internet losing packets but router not measured (10 min loss rule)
    "all_down": "max(internet:all_down)",
    "any_up": "max(internet:internet_up:any)",
    "rtt": f'avg(internet_ping_rtt_avg_ms{{role="internet"}} >= 0 and on(job, instance) ({_FRESH} == 1))',
    "loss": "max(ism:loss_ratio:internet_10m)",
    "gateway": "max by (source) (ism_gateway_info)",
    "active": "max(ism_outage_active)",
    "since": "time() - max(last_over_time(timestamp(ism_outage_active == 1)[7d:1m]))",
    "bytes": "sum(increase(internet_speedtest_download_bytes_total[7d]) + increase(internet_speedtest_upload_bytes_total[7d]))",
    "runs": "sum(changes(internet_speedtest_download_bytes_total[7d]))",
    "router_list": "max by (state) (lan_router_list_status)",  # no series = the router device list is off
}


def _prom(expr: str):
    """Vector result of an instant query as [(labels, float)]; None when Prometheus cannot answer."""
    try:
        url = f"{PROM_URL}/api/v1/query?" + urllib.parse.urlencode({"query": expr})
        with urllib.request.urlopen(url, timeout=2) as r:  # noqa: S310 - fixed http base
            body = json.load(r)
        if body.get("status") != "success":
            return None
        out = []
        for item in body["data"]["result"]:
            v = float(item["value"][1])
            if math.isfinite(v):
                out.append((item.get("metric", {}), v))
        return out
    except Exception:  # noqa: BLE001 - any failure (down, timeout, bad JSON) means unknown
        return None


def _num(res):
    return res[0][1] if res else None


def _size(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{max(1, round(n / 1e6))} MB"


def _every(sec: int) -> str:
    for unit, size in (("hour", 3600), ("minute", 60)):
        if sec % size == 0:
            n = sec // size
            return f"every {unit}" if n == 1 else f"every {n} {unit}s"
    return f"every {sec} seconds"


def _row(state: str, text: str, why: str = "") -> dict:
    return {"state": state, "text": text, "why": why}


def build_status() -> dict:
    with ThreadPoolExecutor(max_workers=len(_Q)) as pool:
        r = dict(zip(_Q, pool.map(_prom, _Q.values())))
    reachable = any(v is not None for v in r.values())
    fresh = _num(r["fresh"])
    env = effective(read_env())
    young = time.time() - STARTED < 120  # the whole container (re)started a moment ago

    # Setup rows
    sources = [m.get("source") for m, _ in (r["gateway"] or [])]
    if env["GATEWAY_IP"] or sources:
        how = "set in .env or Settings" if env["GATEWAY_IP"] or "env" in sources else "found automatically"
        router = _row("ok", f"Router known ({how}).")
    elif fresh is None:
        router = _row("unknown", "Router: can't tell yet.", "Measurements are not available yet.")
    else:
        router = _row("attention", "No router address.",
                      "Without it the monitor cannot tell local WiFi trouble from an ISP outage. Enter your router's IP in Settings.")
    if fresh == 1:
        data = _row("ok", "Measurements are arriving.")
    elif young:
        data = _row("wait", "Starting up.", "The container just started; the first measurements need about a minute.")
    elif not reachable:
        data = _row("attention", "Prometheus is not answering.", "Open Settings and use Restart all, or check the container logs.")
    elif fresh == 0:
        data = _row("attention", "The monitor stopped reporting.", "Probe data is stale. Open Settings and use Restart all, or check the container logs.")
    else:
        data = _row("attention", "No measurements yet.", "The monitor has not reported to Prometheus. Check the container logs.")
    if env["LOADTEST_ENABLED"].lower() == "true":
        try:
            every = _every(int(env["LOADTEST_INTERVAL_SECONDS"]))
        except ValueError:  # a hand-edited .env must not break the homepage
            every = "on a schedule"
        runs, moved = _num(r["runs"]), _num(r["bytes"])
        per_run = moved / runs if runs and runs >= 1 and moved else None
        cost = (f"Uses about {_size(per_run)} per run (measured over the last 7 days)." if per_run
                else "Data use scales with line speed: about 90 MB per run at 50/25 Mbps, gigabytes on gigabit.")
        speed = _row("ok", f"On, {every}.", cost + " Turn it off in Settings on metered or mobile connections.")
    else:
        speed = _row("ok", "Off.", "No speed test traffic is sent.")

    states = {m.get("state") for m, v in (r["router_list"] or []) if v == 1}
    if "blocked" in states:
        router_list = _row("attention", "Login refused.", "The scanner stopped trying so the router cannot lock its admin "
                           "account. Check the router password in Settings: to try the same one again, use Remove, "
                           "save, then enter it again.")
    elif "ok" in states:
        router_list = _row("ok", "On.", "Names, MACs and WiFi band come from the router's device list.")
    elif "error" in states:
        router_list = _row("wait", "Not read at the last try.", "The scanner tries again with a later network scan "
                           "(at most every 5 minutes); see the container logs.")
    elif "waiting" in states:
        router_list = _row("wait", "Starting up.", "The first read follows the next network scan.")
    else:
        router_list = None  # off, or unknown: no row

    # Status at a glance: same verdict order as the rules (local fault first, then ISP, else up).
    fault, state = _num(r["fault"]), "unknown"
    if fresh == 1:
        if _num(r["local"]) == 1 or fault == 2:
            state = "local"
        elif _num(r["all_down"]) == 1 or fault == 1:
            state = "isp"
        elif _num(r["any_up"]) == 1:
            state = "up"
    live = fresh == 1
    active = _num(r["active"])
    status = {
        "state": state,
        "latency_ms": _num(r["rtt"]) if live else None,
        "loss_ratio": _num(r["loss"]) if live else None,
        "no_reply": live and _num(r["rtt"]) is None and _num(r["loss"]) is not None,  # probes ran, none came back
        "outage_active": None if active is None else active == 1,
        "seconds_since_outage": _num(r["since"]),
    }
    attention = any(x["state"] == "attention" for x in (router, data))
    return {"updated": int(time.time()), "setup": {"router": router, "data": data, "speedtest": speed, "router_list": router_list},
            "status": status, "primary": "settings" if attention else "dashboard"}


@app.route("/api/status")
def api_status():
    return jsonify(build_status())


@app.route("/api/save", methods=["POST"])
def save():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _deny(400, "JSON object required.")
    with _lock:  # read-validate-write must not interleave with another save
        try:
            changed, errors = validate(data.get("settings", {}), read_env())
            if errors:
                return jsonify({"ok": False, "errors": errors}), 400
            if changed:
                write_env(changed)
        except OSError as exc:
            app.logger.error("cannot write %s: %s", ENV_PATH, exc)
            return _deny(500, "Cannot write the .env file (read-only, or not mounted as a file). Nothing was saved.")
    # Restart what the changed keys need (server-side, so a stale page can't skip lanscan etc.).
    restart_results = restart_programs(restarts_for(changed)) if data.get("restart") is True else {}
    return jsonify({"ok": True, "saved": sorted(changed), "restarted": restart_results})


@app.route("/api/restart", methods=["POST"])
def restart():
    data = request.get_json(silent=True)
    names = data.get("containers") if isinstance(data, dict) else None
    if not isinstance(names, list):
        return _deny(400, "containers must be a list.")
    return jsonify(restart_programs([n for n in names if isinstance(n, str) and n in PROGRAMS]))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=False)  # 0.0.0.0 inside the container; bind the published port on the host
