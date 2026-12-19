#!/usr/bin/env python3
"""Run every Grafana panel query through /api/ds/query over several time ranges and lint the dashboard JSON.
stdlib only. Per range (RANGES, default 15m,1h,6h,24h,7d,30d): the query succeeds, returns no NaN/Inf, Uptime/Measured
stay within 0-100, counts are integers >= 0, and every instant result equals the same expression run directly on
Prometheus at the same time. Panels must have data at ranges >= 1h unless allowlisted (expected_empty.yml). Env: GRAFANA_URL (default http://localhost:3000), GRAFANA_USER/GRAFANA_PASSWORD or GRAFANA_TOKEN,
SCRAPE_INTERVAL seconds (default 15). Writes out/api_results.json; exit 1 on any FAIL.
Stat/gauge/table panels must also be fresh: their latest non-null point must be under MAX_AGE_S old,
except allowlisted panels (expected_empty.yml) and slow series (SLOW: load test runs every 3 h)."""
import base64, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

BASE = os.environ.get("GRAFANA_URL", "http://localhost:3000").rstrip("/")
HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPE = float(os.environ.get("SCRAPE_INTERVAL", "15"))
HDR = {"Content-Type": "application/json"}
MAX_AGE_S = 300
SNAPSHOT_TYPES = ("stat", "gauge", "bargauge", "table")
SLOW = re.compile(r"speedtest|bufferbloat|loadtest")
RANGES = os.environ.get("RANGES", "15m,1h,6h,24h,7d,30d").split(",")
MAX_POINTS = 1000  # ~ panel width in px, like the browser sends
if os.environ.get("GRAFANA_TOKEN"):
    HDR["Authorization"] = "Bearer " + os.environ["GRAFANA_TOKEN"]
elif os.environ.get("GRAFANA_USER"):
    HDR["Authorization"] = "Basic " + base64.b64encode(
        f'{os.environ["GRAFANA_USER"]}:{os.environ.get("GRAFANA_PASSWORD", "")}'.encode()).decode()


def call(path, body=None):
    req = urllib.request.Request(BASE + path, headers=HDR, data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return {"_http": e.code, **json.loads(e.read())}
        except Exception:
            return {"_http": e.code}


def load_allowlist():
    out, cur = [], None
    p = os.path.join(HERE, "expected_empty.yml")
    if not os.path.exists(p):
        return out
    for line in open(p, encoding="utf-8"):  # tiny parser: avoids a PyYAML dependency
        line = line.split(" #")[0].rstrip() if not line.lstrip().startswith("#") else ""
        m = re.match(r"\s*(- )?(dashboard|panel|reason):\s*(.*)", line)
        if not m:
            continue
        if m.group(1) == "- ":
            cur = {}
            out.append(cur)
        if cur is not None:
            cur[m.group(2)] = m.group(3).strip().strip("\"'")
    return out


ALLOW = load_allowlist()


def allowed(uid, p):
    for a in ALLOW:
        if a.get("dashboard") in (uid, None) and a.get("panel") in (p.get("title"), str(p.get("id"))):
            return a.get("reason", "allowlisted")


def flatten(panels):
    for p in panels:
        yield p
        yield from flatten(p.get("panels", []))


def var_values(dash):
    """Template variable -> first usable value (current, else first option, else label_values lookup)."""
    vals = {}
    for v in dash.get("templating", {}).get("list", []):
        cur = v.get("current", {}).get("value")
        if isinstance(cur, list):
            cur = cur[0] if cur else None
        if cur in (None, "", "$__all"):
            opts = [o["value"] for o in v.get("options", []) if o.get("value") not in ("$__all", "")]
            cur = opts[0] if opts else None
        q = v.get("query")
        q = q.get("query", "") if isinstance(q, dict) else (q or "")
        m = re.match(r"\s*label_values\((?:.*,\s*)?(\w+)\)", q)
        if cur is None and m and v.get("datasource"):
            r = call(f'/api/datasources/proxy/uid/{v["datasource"].get("uid")}/api/v1/label/{m.group(1)}/values')
            cur = (r.get("data") or [None])[0] if isinstance(r, dict) else None
        vals[v["name"]] = cur if cur is not None else ".*"
    return vals


def subst(expr, vars_):
    """Dashboard variables only: Grafana itself interpolates $__interval, $__range, ... per time range."""
    for k, val in vars_.items():
        expr = expr.replace("${" + k + "}", str(val)).replace("$" + k, str(val))
    return expr


def has_value(frames):
    for f in frames:
        fields = f.get("schema", {}).get("fields", [])
        cols = f.get("data", {}).get("values", [])
        for i, c in enumerate(cols):
            if i < len(fields) and fields[i].get("type") == "time":
                continue
            if any(x is not None for x in c):
                return True
    return False


def latest_ts(frames):
    """Epoch seconds of the newest time-stamped non-null value, or None."""
    best = None
    for f in frames:
        fields = f.get("schema", {}).get("fields", [])
        cols = f.get("data", {}).get("values", [])
        ti = next((i for i, x in enumerate(fields) if x.get("type") == "time"), None)
        if ti is None or ti >= len(cols):
            continue
        for i, c in enumerate(cols):
            if i == ti:
                continue
            for t, x in zip(cols[ti], c):
                if x is not None and (best is None or t / 1000 > best):
                    best = t / 1000
    return best


def dur_s(s):
    m = re.fullmatch(r"(\d+)([smhdw])", s)
    return int(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[m.group(2)] if m else None


def lint(dash):
    """Return list of (panel_title_or_None, reason)."""
    bad = []
    if dash.get("timezone") != "browser":
        bad.append((None, f'dashboard timezone is {dash.get("timezone")!r}, expected "browser"'))
    txt = json.dumps(dash)
    for m in set(re.findall(r"(?<![\d.])(?:10(?:\.\d{1,3}){3}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}|192\.168(?:\.\d{1,3}){2})(?![\d])", txt)):
        bad.append((None, f"hard-coded private IP {m}"))
    for m in set(re.findall(r"\b(?:Africa|America|Antarctica|Asia|Atlantic|Australia|Europe|Indian|Pacific)/[A-Za-z_]+", txt)):
        bad.append((None, f"hard-coded timezone {m}"))
    for p in flatten(dash.get("panels", [])):
        for t in p.get("targets", []):
            for fn, w in re.findall(r"\b(rate|irate|increase|delta|idelta|deriv)\([^()]*?\[([^\]:]+)(?::[^\]]*)?\]", t.get("expr", "")):
                if w.startswith("$__rate_interval") or w.startswith("$__range") or w.startswith("${__range"):
                    continue
                d = dur_s(w)
                if d is None or d < 2 * SCRAPE:
                    bad.append((p.get("title"), f"{fn}[{w}] window must be $__rate_interval or >= {2*SCRAPE:g}s"))
    return bad


def frame_values(frames):
    """Non-time values of all frames, plus a list of NaN/Inf problems (Grafana encodes them in data.entities)."""
    vals, bad = [], []
    for f in frames:
        fields = f.get("schema", {}).get("fields", [])
        cols = f.get("data", {}).get("values", [])
        for i, c in enumerate(cols):
            if i < len(fields) and fields[i].get("type") != "number":
                continue
            vals += [x for x in c if x is not None]
        for i, e in enumerate(f.get("data", {}).get("entities") or []):
            if e and any(e.get(k) for k in ("NaN", "Inf", "NegInf")) and not (i < len(fields) and fields[i].get("type") == "time"):
                bad.append(f'{fields[i].get("name") if i < len(fields) else i}: {e}')
    return vals, bad


def executed_expr(frames):
    for f in frames:
        m = re.search(r"Expr: (.*?)\nStep:", f.get("schema", {}).get("meta", {}).get("executedQueryString", ""), re.S)
        if m:
            return m.group(1)


PERCENT = re.compile(r"^(Uptime|Measured)")
COUNTS = {"Outages in Range": None, "Outage Summary per Scope": ("B", "C"), "Responding now": None,
          "Known devices": None, "Latest Speed": ("C",)}


def check_invariants(title, ref, vals):
    out = []
    if PERCENT.match(title) and any(not 0 <= v <= 100 for v in vals):
        out.append(f"{ref}: outside 0-100: {vals}")
    refs = next((r for t, r in COUNTS.items() if title.startswith(t)), False)
    if refs is not False and (refs is None or ref in refs) and any(v < 0 or v != int(v) for v in vals):
        out.append(f"{ref}: count not an integer >= 0: {vals}")
    return out


def prom_instant(uid, expr, t):
    r = call(f"/api/datasources/proxy/uid/{uid}/api/v1/query?" + urllib.parse.urlencode({"query": expr, "time": t}))
    res = (r.get("data") or {}).get("result")
    if r.get("status") != "success" or res is None:
        return None
    if (r["data"].get("resultType")) == "scalar":
        res = [{"value": res}]
    return sorted(float(x["value"][1]) for x in res)


def same(a, b):
    return len(a) == len(b) and all(abs(x - y) <= 1e-6 * max(1, abs(x)) or (x != x and y != y) for x, y in zip(a, b))


def main():
    rows = []  # dashboard, panel, status, reason
    h = call("/api/health")
    if "version" not in h:
        print(f"Grafana not reachable at {BASE}: {h}")
        sys.exit(2)
    ds_cache = {}

    def ds_ok(uid):
        if uid not in ds_cache:
            ds_cache[uid] = "id" in call(f"/api/datasources/uid/{uid}")
        return ds_cache[uid]

    default_ds = next((d for d in call("/api/datasources") if d.get("isDefault")), {})
    compared = []
    for s in call("/api/search?type=dash-db&limit=5000"):
        dash = call("/api/dashboards/uid/" + s["uid"])["dashboard"]
        dt = dash.get("title", s["uid"])
        for pt, why in lint(dash):
            rows.append([dt, pt or "(dashboard)", "FAIL", "lint: " + why])
        vars_ = var_values(dash)
        for p in flatten(dash.get("panels", [])):
            if p.get("type") in ("row", "text") or not p.get("targets"):
                continue
            title = p.get("title") or f'panel {p["id"]}'
            reasons, empty, stale = [], [], []
            for rng in RANGES:
                to_ms = int((time.time() - 60) * 1000)  # a minute back: no sample lands between the Grafana and direct query
                span_ms = dur_s(rng) * 1000
                got_any = False
                for t in p["targets"]:
                    if t.get("hide"):
                        continue
                    ref = t.get("refId", "A")
                    tag = f"[{rng}] {ref}"
                    ds = t.get("datasource") or p.get("datasource") or {}
                    uid = ds.get("uid") if isinstance(ds, dict) else ds
                    if isinstance(uid, str) and uid.startswith("$"):
                        uid = vars_.get(uid.strip("${}"), uid)
                    uid = uid or default_ds.get("uid")
                    if not uid or not ds_ok(uid):
                        reasons.append(f"{ref}: datasource {uid!r} does not exist")
                        continue
                    q = {k: (subst(v, vars_) if isinstance(v, str) else v) for k, v in t.items() if k != "datasource"}
                    q.update(refId=ref, datasource={"uid": uid, "type": ds.get("type") if isinstance(ds, dict) else None or default_ds.get("type")},
                             intervalMs=max(15000, span_ms // MAX_POINTS), maxDataPoints=MAX_POINTS)
                    if p.get("interval") and "interval" not in q:
                        q["interval"] = p["interval"]
                    if "instant" not in q and "range" not in q:
                        q["range"] = True
                    r = call("/api/ds/query", {"queries": [q], "from": str(to_ms - span_ms), "to": str(to_ms)})
                    res = r.get("results", {}).get(ref)
                    if res is None:
                        reasons.append(f'{tag}: query failed: {r.get("message") or r}')
                        continue
                    if res.get("error"):
                        reasons.append(f'{tag}: error: {res["error"]}')
                        continue
                    frames = res.get("frames", [])
                    vals, nan = frame_values(frames)
                    reasons += [f"{tag}: NaN/Inf in {x}" for x in nan]
                    reasons += [f"{tag}: {x}" for x in check_invariants(title, ref, vals)]
                    got_any |= has_value(frames)
                    if q.get("instant") and vals:
                        expr = executed_expr(frames)
                        direct = prom_instant(uid, expr, to_ms / 1000) if expr else None
                        compared.append([title, rng, ref, sorted(vals), direct])
                        if direct is None or not same(sorted(vals), direct):
                            reasons.append(f"{tag}: Grafana {sorted(vals)} != Prometheus {direct} for {expr}")
                    if rng == "1h" and has_value(frames) and p.get("type") in SNAPSHOT_TYPES and not SLOW.search(q.get("expr", "")):
                        ts = latest_ts(frames)
                        if ts is not None and to_ms / 1000 - ts > MAX_AGE_S:
                            stale.append(f'{tag}: stale, latest point {to_ms / 1000 - ts:.0f}s old ({q.get("expr")})')
                if not got_any and dur_s(rng) >= 3600:
                    empty.append(f"[{rng}] no non-null data")
            a = allowed(s["uid"], p)
            if stale and not a:
                reasons += stale
            if reasons:
                rows.append([dt, title, "FAIL", "; ".join(reasons + empty)])
            elif empty and a:
                rows.append([dt, title, "SKIP", a])
            elif empty:
                rows.append([dt, title, "FAIL", "; ".join(empty)])
            else:
                rows.append([dt, title, "PASS", ""])
    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    json.dump(rows, open(os.path.join(HERE, "out", "api_results.json"), "w"), indent=1)
    json.dump(compared, open(os.path.join(HERE, "out", "api_compared.json"), "w"), indent=1)
    for r in rows:
        print(" | ".join(r))
    fails = sum(r[2] == "FAIL" for r in rows)
    print(f"\nAPI: {sum(r[2]=='PASS' for r in rows)} pass, {sum(r[2]=='SKIP' for r in rows)} skip, {fails} fail; "
          f"{len(compared)} instant results matched against Prometheus over {', '.join(RANGES)}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
