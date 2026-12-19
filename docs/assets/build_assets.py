"""Writes the README SVGs to docs/assets/ as <name>-light.svg and <name>-dark.svg.

One template per asset; the two files differ only in colour tokens, so GitHub's
<picture> + prefers-color-scheme can pick the one matching the viewer's GitHub theme.
Run from the repo root: python3 docs/assets/build_assets.py [output dir, default: this script's folder]
"""
import math
import random
import sys
from pathlib import Path

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent

# Token system. Dark values are Grafana's classic palette (what the dashboard screenshots show);
# light values are the same hues darkened to >= 4.5:1 on #ffffff (contrast ratios in tokens.json).
TOKENS = {
    "light": dict(page="#ffffff", ink="#1f2328", muted="#57606a", healthy="#1d7a33", degraded="#955f00",
                  outage="#c8202f", local="#1f62c9", isp="#8a3fc0", on="#ffffff", line="#d0d7de"),
    "dark": dict(page="#0d1117", ink="#e6edf3", muted="#9ea7b3", healthy="#73bf69", degraded="#ff9830",
                 outage="#f2495c", local="#5794f2", isp="#b877d9", on="#0d1117", line="#30363d"),
}
SANS = 'system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif'
MONO = 'ui-monospace,SFMono-Regular,Menlo,Consolas,monospace'

# Type scale (SVG user units; hero is 800 wide, diagrams 720-760 wide, shown at up to 1x).
# Tracking tightens as size grows, leading is set per line by y offsets.
BASE_CSS = f"""
text{{font-family:{SANS};fill:var(--ink)}}
.display{{font-size:44px;font-weight:700;letter-spacing:-1px}}
.title{{font-size:21px;font-weight:650;letter-spacing:-.2px}}
.body{{font-size:19px;font-weight:500}}
.cap{{font-size:17px;font-weight:500;fill:var(--muted);letter-spacing:.1px}}
.data{{font-family:{MONO};font-size:16px;font-weight:500;letter-spacing:0}}
.muted{{fill:var(--muted)}} .b{{font-weight:700}}
.halo{{paint-order:stroke;stroke:var(--page);stroke-width:8px;stroke-linejoin:round}}
"""


def svg(name, w, h, title, desc, body, extra_css=""):
    for mode, t in TOKENS.items():
        vars_ = ";".join(f"--{k}:{v}" for k, v in t.items())
        doc = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'role="img" aria-labelledby="t d">\n<title id="t">{title}</title>\n<desc id="d">{desc}</desc>\n'
            f"<style>svg{{{vars_}}}{BASE_CSS}{extra_css}</style>\n{body}\n</svg>\n"
        )
        (OUT / f"{name}-{mode}.svg").write_text(doc, encoding="utf-8")


def pts(points):
    return " ".join(f"{x:g},{y:.1f}" for x, y in points)


def check(x, y, colour, s=1.0):
    return (f'<path d="M{x-7*s:g} {y:g}l{5*s:g} {5*s:g} {10*s:g}-{11*s:g}" fill="none" stroke="var(--{colour})" '
            f'stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')


def cross(x, y, colour, s=1.0, cls="", style=""):
    d = 6 * s
    return (f'<path class="{cls}" style="{style}" d="M{x-d:g} {y-d:g}l{2*d:g} {2*d:g}M{x+d:g} {y-d:g}l-{2*d:g} {2*d:g}" '
            f'fill="none" stroke="var(--{colour})" stroke-width="3" stroke-linecap="round"/>')


def chip(cx, cy, text, colour, w):
    return (f'<rect x="{cx-w/2:g}" y="{cy-17:g}" width="{w:g}" height="34" rx="17" fill="var(--{colour})"/>'
            f'<text x="{cx:g}" y="{cy+6:g}" text-anchor="middle" class="body b" style="fill:var(--on);font-size:17px">{text}</text>')


# --------------------------------------------------------------------------- hero
def hero():
    rnd = random.Random(7)
    step, x0, x1 = 18, 150, 762
    gap_a, gap_b = 456, 600            # last point before the drop, first point after
    v = 210.0                          # px per second: one "time cursor" for every layer
    lead = 0.2

    def t(x):
        return lead + (x - x0) / v

    inet, router = [], []
    for x in range(x0, x1 + 1, step):
        y = 212 + rnd.uniform(-4, 4)
        if 276 <= x <= 348:                      # latency spike
            y -= 44 * math.sin(math.pi * (x - 276) / 72) + rnd.uniform(0, 4)
        if gap_b <= x <= gap_b + 24:             # brief wobble on recovery
            y -= 10 - (x - gap_b) / 3
        inet.append((x, y))
        router.append((x, 302 + rnd.uniform(-1.4, 1.4)))
    before = [p for p in inet if p[0] <= gap_a]
    after = [p for p in inet if p[0] >= gap_b]
    spike = [p for p in inet if 276 <= p[0] <= 348]
    xs = list(range(gap_a + step, gap_b, step))   # failed probe rounds
    band_l, band_r = gap_a + 6, gap_b - 6
    third = xs[2]                                  # outage opens after 3 failed rounds
    k = (third + 6 - band_l) / (band_r - band_l)

    css = f"""
@keyframes draw{{from{{stroke-dashoffset:1}}to{{stroke-dashoffset:0}}}}
@keyframes fade{{from{{opacity:0}}to{{opacity:1}}}}
@keyframes grow{{from{{transform:scaleX({k:.3f})}}to{{transform:none}}}}
@keyframes rise{{from{{opacity:0;transform:translateY(8px)}}to{{opacity:1;transform:none}}}}
.tr{{fill:none;stroke-width:2.6;stroke-linejoin:round;stroke-linecap:round;stroke-dasharray:1;
  animation:draw linear both}}
.f{{animation:fade .2s ease-out both}}
.band{{transform-box:fill-box;transform-origin:0 0;animation:fade .2s ease-out both,grow linear both}}
.chip{{animation:rise .4s cubic-bezier(.2,.8,.2,1) both}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
"""
    a = lambda d, dur=None: f"animation-delay:{d:.2f}s" + (f";animation-duration:{dur:.2f}s" if dur else "")
    band_style = f"animation-delay:{t(third):.2f}s,{t(third):.2f}s;animation-duration:.2s,{t(band_r)-t(third):.2f}s"
    body = f"""
<text x="32" y="66" class="display">Internet Stability Monitor</text>
<text x="32" y="104" class="body muted" style="font-size:21px">Every drop, spike and slowdown, and which side of your router caused it.</text>
<rect class="band" style="{band_style}" x="{band_l}" y="150" width="{band_r-band_l}" height="186" rx="10" fill="var(--outage)" fill-opacity=".12"/>
<text class="f title" style="{a(t(third))};fill:var(--outage)" x="{(band_l+band_r)/2:g}" y="142" text-anchor="middle">Outage</text>
<text x="32" y="219" class="title" style="fill:var(--isp)">Internet</text>
<text x="32" y="309" class="title" style="fill:var(--local)">Router</text>
<polyline class="tr" pathLength="1" style="stroke:var(--isp);{a(lead, t(gap_a)-lead)}" points="{pts(before)}"/>
<polyline class="tr" pathLength="1" style="stroke:var(--degraded);stroke-width:3.4;{a(t(276), (348-276)/v)}" points="{pts(spike)}"/>
<text class="f cap b" style="{a(t(312))};fill:var(--degraded);font-size:19px" x="312" y="152" text-anchor="middle">Spike</text>
{''.join(cross(x, 212, 'outage', .7, 'f', a(t(x))) for x in xs)}
<polyline class="tr" pathLength="1" style="stroke:var(--isp);{a(t(gap_b), t(x1)-t(gap_b))}" points="{pts(after)}"/>
<polyline class="tr" pathLength="1" style="stroke:var(--local);{a(lead, t(x1)-lead)}" points="{pts(router)}"/>
<text class="f cap" style="{a(t(band_r-24))};fill:var(--local);font-size:19px" x="{(band_l+band_r)/2:g}" y="286" text-anchor="middle">still answers</text>
<text class="f cap" style="{a(t(xs[1]))};fill:var(--outage);font-size:19px" x="{(band_l+band_r)/2:g}" y="246" text-anchor="middle">no reply</text>
<g class="chip" style="animation-delay:{t(gap_b)+.15:.2f}s">
<path d="M{(band_l+band_r)/2:g} 336v14" stroke="var(--isp)" stroke-width="2"/>
{chip((band_l+band_r)/2, 368, 'Verdict: ISP', 'isp', 168)}
</g>"""
    svg("hero", 800, 400,
        "Internet Stability Monitor",
        "A latency trace for the internet and one for the router. The internet trace spikes, then breaks off "
        "with failed probes marked as crosses while the router keeps answering; the gap is marked Outage and "
        "the verdict is ISP.",
        body, css)


# --------------------------------------------------------------------------- icons (64 x 64 grid, 2.5 stroke)
S = 'fill="none" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"'


def ico_laptop(c):
    return (f'<g {S} stroke="var(--{c})"><rect x="13" y="16" width="38" height="25" rx="3"/>'
            f'<path d="M7 47h50"/><path d="M19 33l5-4 4 3 5-8 4 5 5-2" stroke-width="2"/></g>')


def ico_router(c):
    return (f'<g {S} stroke="var(--{c})"><rect x="9" y="31" width="46" height="17" rx="4"/>'
            f'<path d="M19 31l-4-14M45 31l4-14"/><circle cx="19" cy="39.5" r="1.6" fill="var(--{c})"/>'
            f'<circle cx="26" cy="39.5" r="1.6" fill="var(--{c})"/></g>')


def ico_isp(c):
    return (f'<g {S} stroke="var(--{c})"><rect x="16" y="9" width="32" height="46" rx="4"/>'
            f'<path d="M16 24h32M16 39h32M23 16.5h10M23 31.5h10M23 46.5h10"/></g>')


def ico_globe(c):
    return (f'<g {S} stroke="var(--{c})"><circle cx="32" cy="32" r="21"/><ellipse cx="32" cy="32" rx="9" ry="21"/>'
            f'<path d="M11 32h42M15 21h34M15 43h34"/></g>')


def ico_trace():
    return (f'<g {S} stroke="var(--ink)"><path d="M8 38l5-3 4 4 4-15 4 13 4-2"/><path d="M46 37l4-3 6 2"/></g>'
            + cross(37.5, 36, "outage", .45))


def ico_timer():
    return (f'<g {S} stroke="var(--ink)"><circle cx="32" cy="36" r="17"/><path d="M27 12h10M32 12v7M32 36l7-8"/>'
            f'<path d="M47 19l3-3"/></g>')


def ico_path():
    return (f'<path d="M14 44L27 24 40 40 52 20" {S} stroke="var(--ink)"/>'
            f'<circle cx="14" cy="44" r="5.5" fill="var(--local)"/><circle cx="27" cy="24" r="5.5" fill="var(--local)"/>'
            f'<circle cx="40" cy="40" r="5.5" fill="var(--isp)"/><circle cx="52" cy="20" r="5.5" fill="var(--isp)"/>')


def ico_gauge():
    def arc(a0, a1, c):
        r, cx, cy = 20, 32, 42
        p = lambda a: (cx + r * math.cos(math.radians(a)), cy - r * math.sin(math.radians(a)))
        (x0, y0), (x1, y1) = p(a0), p(a1)
        return f'<path d="M{x0:.1f} {y0:.1f}A{r} {r} 0 0 1 {x1:.1f} {y1:.1f}" fill="none" stroke-width="4" stroke="var(--{c})"/>'
    return (arc(180, 124, "healthy") + arc(118, 62, "degraded") + arc(56, 0, "outage")
            + f'<path d="M32 42l9-11" {S} stroke="var(--ink)"/><circle cx="32" cy="42" r="3" fill="var(--ink)"/>')


def ico_devices():
    out = ""
    for i, (x, y) in enumerate([(16, 22), (32, 22), (48, 22), (16, 42), (32, 42), (48, 42)]):
        out += (f'<circle cx="{x}" cy="{y}" r="5.5" fill="none" stroke="var(--local)" stroke-width="2.5"/>' if i == 5
                else f'<circle cx="{x}" cy="{y}" r="6" fill="var(--local)"/>')
    return out


def ico_bell():
    return (f'<g {S} stroke="var(--ink)"><path d="M18 42V30a14 14 0 0 1 28 0v12l4 5H14z"/><path d="M27 52a5 5 0 0 0 10 0"/></g>'
            f'<circle cx="46" cy="16" r="6" fill="var(--outage)"/>')


def tile(x, y, icon, colour=None, size=64):
    fill = f'var(--{colour})' if colour else 'var(--ink)'
    op = ".13" if colour else ".06"
    sc = size / 64
    return (f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="{16*sc:g}" fill="{fill}" fill-opacity="{op}"/>'
            f'<g transform="translate({x} {y}) scale({sc:g})">{icon}</g>')


# --------------------------------------------------------------------------- local or ISP explainer
def explainer():
    cols = [(90, "Monitor", ico_laptop, "local"), (270, "Router", ico_router, "local"),
            (450, "ISP", ico_isp, "isp"), (630, "Internet", ico_globe, "isp")]
    b = []
    b.append('<rect x="12" y="12" width="336" height="40" rx="20" fill="var(--local)" fill-opacity=".12"/>'
             '<text x="180" y="38.5" text-anchor="middle" class="title" style="fill:var(--local)">Local network</text>'
             '<rect x="372" y="12" width="336" height="40" rx="20" fill="var(--isp)" fill-opacity=".12"/>'
             '<text x="540" y="38.5" text-anchor="middle" class="title" style="fill:var(--isp)">ISP / internet</text>'
             )
    for x, name, ic, c in cols:
        b.append(tile(x - 36, 72, ic(c), c, 72))
        b.append(f'<text x="{x}" y="172" text-anchor="middle" class="title">{name}</text>')
        b.append(f'<path d="M{x} 186v110" stroke="var(--line)" stroke-width="2" stroke-dasharray="2 5"/>')
    arrow = lambda y, x1, c: (f'<path d="M90 {y}H{x1-4}" stroke="var(--{c})" stroke-width="3" stroke-linecap="round"/>'
                              f'<path d="M{x1-14} {y-7}l10 7-10 7" fill="none" stroke="var(--{c})" stroke-width="3" '
                              f'stroke-linecap="round" stroke-linejoin="round"/><circle cx="90" cy="{y}" r="5" fill="var(--{c})"/>')
    b.append('<text x="104" y="222" class="cap b halo" style="fill:var(--local)">ping the router</text>')
    b.append(arrow(236, 270, "local"))
    b.append('<text x="104" y="270" class="cap b halo" style="fill:var(--isp)">ping 1.1.1.1, 8.8.8.8, 9.9.9.9 · time DNS and HTTP</text>')
    b.append(arrow(284, 630, "isp"))
    # verdict table
    b.append('<text x="40" y="342" class="cap b">Router</text><text x="230" y="342" class="cap b">Internet</text>'
             '<text x="440" y="342" class="cap b">Verdict</text>')
    rows = [(("healthy", "answers", check), ("healthy", "answers", check), ("All good", "healthy", 116)),
            (("healthy", "answers", check), ("outage", "no reply", cross), ("ISP", "isp", 72)),
            (("outage", "no reply", cross), ("muted", "can't tell", None), ("Local network", "local", 150))]
    for i, (r, n, (vt, vc, vw)) in enumerate(rows):
        y = 356 + i * 62
        b.append(f'<rect x="12" y="{y}" width="696" height="52" rx="12" fill="var(--ink)" fill-opacity=".05"/>')
        for x, (c, word, mark) in ((40, r), (230, n)):
            b.append(mark(x + 9, y + 26, c, .9) if mark else
                     f'<path d="M{x+2} {y+26}h14" stroke="var(--muted)" stroke-width="3" stroke-linecap="round"/>')
            b.append(f'<text x="{x+30}" y="{y+32.5}" class="body">{word}</text>')
        b.append(chip(440 + vw / 2, y + 26, vt, vc, vw))
    b.append('<text x="12" y="572" class="cap">ISP means every internet target fails while the router answers.</text>'
             '<text x="12" y="598" class="cap">An outage opens after 3 failed rounds in a row; a round runs every 30 s.</text>')
    svg("local-or-isp", 720, 610, "Local network or ISP?",
        "The monitor pings the router and three internet targets, 1.1.1.1, 8.8.8.8 and 9.9.9.9. If both answer, all "
        "good. If the router answers but the internet does not, the verdict is ISP. If the router does not answer, "
        "the verdict is local network, and the internet cannot be judged.",
        "\n".join(b))


# --------------------------------------------------------------------------- feature grid
FEATURES = [
    (ico_trace, "Latency, jitter, loss", "10 pings per target every 30 s"),
    (ico_timer, "DNS and HTTP timing", "lookup time and full GET time"),
    (ico_path, "Path, hop by hop", "traceroute every 10 minutes"),
    (ico_gauge, "Speed and bufferbloat", "speed test + A-F grade every 3 h"),
    (ico_devices, "Devices on the network", "nmap, mDNS, SSDP, DHCP, ports"),
    (ico_bell, "Outage log and alerts", "local or ISP; optional WhatsApp"),
]


def features():
    b = []
    for i, (ic, title, sub) in enumerate(FEATURES):
        x, y = (i % 2) * 380, (i // 2) * 112
        b.append(tile(x + 4, y + 8, ic()))
        b.append(f'<text x="{x+88}" y="{y+36}" class="title">{title}</text>')
        b.append(f'<text x="{x+88}" y="{y+64}" class="cap">{sub}</text>')
    svg("features", 760, 320, "What it measures",
        "Six measurements: latency, jitter and packet loss from 10 pings per target every 30 seconds; DNS lookup "
        "and HTTP GET time; the path hop by hop every 10 minutes; a speed test with an A to F bufferbloat grade "
        "every 3 hours; devices and open ports on the local network; and an outage log, local network or ISP, "
        "with optional WhatsApp alerts.",
        "\n".join(b).replace("A-F", "A–F"))


# --------------------------------------------------------------------------- architecture
def architecture():
    def box(x, y, title, port, lines, primary=False, w=208, h=144):
        pw = 14 + 9.6 * len(port)
        s = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="var(--ink)" fill-opacity=".04" '
             f'stroke="var(--line)" stroke-width="1.5"/>'
             f'<text x="{x+16}" y="{y+34}" class="title">{title}</text>'
             f'<rect x="{x+14}" y="{y+46}" width="{pw:g}" height="26" rx="13" fill="var(--ink)" fill-opacity="{1 if primary else .09}"/>'
             f'<text x="{x+14+pw/2:g}" y="{y+64}" text-anchor="middle" class="data" '
             f'style="fill:var(--{"page" if primary else "ink"})">{port}</text>')
        for j, ln in enumerate(lines):
            s += f'<text x="{x+16}" y="{y+100+j*24}" class="cap">{ln}</text>'
        return s

    def arr(d, x, y):
        return (f'<path d="{d}" fill="none" stroke="var(--muted)" stroke-width="2"/>'
                f'<path d="M{x-7} {y-7}l7 7-7 7" fill="none" stroke="var(--muted)" stroke-width="2" '
                f'stroke-linecap="round" stroke-linejoin="round"/>')
    b = [
        '<text x="2" y="24" class="cap b">One Docker container; supervisord runs five programs</text>',
        '<rect x="2" y="40" width="716" height="356" rx="18" fill="none" stroke="var(--muted)" stroke-width="1.5" stroke-dasharray="6 6"/>',
        box(24, 64, "Monitor", ":8000", ["ping, DNS, HTTP,", "path, speed test"]),
        box(256, 64, "Prometheus", ":9090", ["scrapes every 15 s", "keeps 30 days"]),
        box(488, 64, "Grafana", ":3000", ["the dashboard:", "open this one"], primary=True),
        box(24, 228, "Network scan", ":8001", ["devices, open ports"]),
        box(256, 228, "Settings page", ":8080", ["edits .env, restarts", "what changed"]),
        box(488, 228, "Data volume", "/data", ["history, outage log"]),
        arr("M232 136H256", 256, 136),
        arr("M232 300H244V164H256", 256, 164),
        arr("M464 136H488", 488, 136),
    ]
    svg("architecture", 720, 400, "How it runs",
        "One Docker container. supervisord runs five programs: the monitor (ping, DNS, HTTP, path and speed test, "
        "metrics on port 8000), the network scan (devices and open ports, metrics on port 8001), Prometheus "
        "(port 9090, scrapes every 15 seconds, keeps 30 days), Grafana (the dashboard, port 3000) and the "
        "settings page (port 8080, edits .env and restarts what changed). History and the outage log live in "
        "the ism-data volume at /data.",
        "\n".join(b))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    hero(); explainer(); features(); architecture()
    for f in sorted(OUT.glob("*.svg")):
        print(f"{f.name:28} {f.stat().st_size/1024:5.1f} KB")
