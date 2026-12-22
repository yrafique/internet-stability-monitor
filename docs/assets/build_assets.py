"""Writes the README's drawn images to docs/assets/ as <name>-light.svg and <name>-dark.svg, the project
icon as icon.svg, and the contrast measurements of the diagrams' text to docs/assets/tokens.json.

Run from the repo root: python3 docs/assets/build_assets.py [output dir, default: this script's folder]

The two files of a pair differ only in colour tokens, so GitHub's <picture> + prefers-color-scheme
(which GitHub maps to the viewer's GitHub theme) picks the right one. Rules that keep them identical
on GitHub in Chromium, Safari/WebKit, the mobile app and plain SVG renderers:
  - every diagram sits on its own opaque rounded card, so it never depends on the page colour
    (GitHub dark dimmed, high contrast, a wrongly picked variant, the raw file opened on its own);
  - colours are plain hex attributes (no CSS variables), fonts are attributes with a system-font
    stack (no web fonts), and no text gets a stroke halo (WebKit paints each glyph's stroke over
    its neighbour) or sits on a line;
  - every text run is checked against the room it has with a deliberately wide width estimate
    (DejaVu Sans, the widest common fallback), so a font swap cannot make it overflow;
  - diagrams are 640 units wide with text of 22 units or more, about 11 px on a 390 px phone;
  - the only animation is the hero's traces being drawn once, left to right; the static frame is the
    finished picture, and it is what prefers-reduced-motion shows.
"""
import json
import xml.etree.ElementTree as ET
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE

# Colour language (dark = Grafana's classic palette, what the dashboard shows; light = the same hues
# darkened to >= 4.5:1). page = GitHub page, card = diagram surface, line = hairlines.
TOKENS = {
    "light": dict(page="#ffffff", card="#f6f8fa", line="#d0d7de", ink="#1f2328", muted="#59636e",
                  healthy="#1a7431", degraded="#8a5800", outage="#c21d2c", local="#1d5fc4", isp="#8239b8",
                  on="#ffffff"),
    "dark": dict(page="#0d1117", card="#161b22", line="#30363d", ink="#e6edf3", muted="#9ea7b3",
                 healthy="#73bf69", degraded="#ff9830", outage="#f2495c", local="#5794f2", isp="#b877d9",
                 on="#0d1117"),
}
ROLES = dict(ink="primary text", muted="secondary text", healthy="up / all good / get started",
             degraded="spike, slow, caution", outage="down, failed probe, problems",
             local="your side: monitor, WiFi, LAN, router", isp="their side: ISP and internet")
SANS = "-apple-system,BlinkMacSystemFont,'SF Pro Display','Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
MIN_TEXT = 22          # smallest text size in a 640-wide diagram (~11 px at 390 px phone width)


# --------------------------------------------------------------------------- colour maths
def rgb(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def mix(fg, bg, a):
    """Opaque hex of fg at opacity a over bg (no fill-opacity: some renderers drop it)."""
    return "#" + "".join(f"{round(f * a + b * (1 - a)):02x}" for f, b in zip(rgb(fg), rgb(bg)))


def lum(h):
    c = [v / 255 for v in rgb(h)]
    c = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return round((la + 0.05) / (lb + 0.05), 2)


TEXT_PAIRS = {}   # (mode, label) -> ratio, filled while drawing; every pair must be >= 4.5


def use_text(t, fg, bg, label):
    TEXT_PAIRS[(t["mode"], label)] = contrast(t[fg] if fg in t else fg, t[bg] if bg in t else bg)


# --------------------------------------------------------------------------- text
# Per-character advance of DejaVu Sans / DejaVu Sans Mono in em (wider than SF, Segoe, Roboto, Arial),
# so a run that fits here fits in every font the stack can fall back to.
NARROW, WIDE = set("iljtfr.,:;'!|() "), set("mwMWGOQDHNU@%")


def est(s, size, bold=False, mono=False):
    if mono:
        return len(s) * 0.61 * size
    w = sum(0.34 if c in NARROW else 0.86 if c in WIDE else 0.7 if c.isupper() or c.isdigit() else 0.6 for c in s)
    return w * size * (1.07 if bold else 1.0)


def text(t, x, y, s, size, fill, room, bold=False, mono=False, anchor="start", weight=None):
    """A text run that must fit in `room` units; fails the build if it might not."""
    assert size >= MIN_TEXT, f"{s!r}: {size} < {MIN_TEXT}"
    w = est(s, size, bold, mono)
    assert w <= room, f"{s!r} needs ~{w:.0f} units, has {room}"
    fw = weight or (700 if bold else 500)
    return (f'<text x="{x:g}" y="{y:g}" font-family="{MONO if mono else SANS}" font-size="{size}" '
            f'font-weight="{fw}" fill="{t[fill] if fill in t else fill}"'
            + (f' letter-spacing="{-size * .02:g}"' if size >= 30 else "")
            + (f' text-anchor="{anchor}"' if anchor != "start" else "") + f">{s}</text>")


def svg(name, w, h, title, desc, draw, css="", card=True):
    for mode, base in TOKENS.items():
        t = dict(base, mode=mode)
        body = draw(t)
        bg = (f'<rect x="1" y="1" width="{w-2}" height="{h-2}" rx="18" fill="{t["card"]}" '
              f'stroke="{t["line"]}" stroke-width="1.5"/>\n') if card else ""
        style = f"<style>{css}</style>\n" if css else ""
        doc = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
               f'role="img" aria-labelledby="t d">\n<title id="t">{title}</title>\n<desc id="d">{desc}</desc>\n'
               f"{style}{bg}{body}\n</svg>\n")
        assert "var(" not in doc and "halo" not in doc
        ET.fromstring(doc)  # must be well-formed XML: browsers show nothing for a broken SVG
        (OUT / f"{name}-{mode}.svg").write_text(doc, encoding="utf-8")


def pts(points):
    return " ".join(f"{x:g},{y:.1f}" for x, y in points)


def check(x, y, c, s=1.0):
    return (f'<path d="M{x-7*s:g} {y:g}l{5*s:g} {5*s:g} {10*s:g}-{11*s:g}" fill="none" stroke="{c}" '
            f'stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')


def cross(x, y, c, s=1.0):
    d = 6 * s
    return (f'<path d="M{x-d:g} {y-d:g}l{2*d:g} {2*d:g}M{x+d:g} {y-d:g}l-{2*d:g} {2*d:g}" '
            f'fill="none" stroke="{c}" stroke-width="3" stroke-linecap="round"/>')


def chip(t, cx, cy, label, colour, size=22, h=40):
    w = est(label, size, bold=True) + 30
    use_text(t, "on", colour, f"{label} chip label")
    return (f'<rect x="{cx-w/2:g}" y="{cy-h/2:g}" width="{w:g}" height="{h}" rx="{h/2:g}" fill="{t[colour]}"/>'
            + text(t, cx, cy + size * 0.36, label, size, "on", w - 20, bold=True, anchor="middle"))


# --------------------------------------------------------------------------- project icon
ICON = ('<defs><linearGradient id="tile" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#2a97ff"/>'
        '<stop offset="1" stop-color="#0a6fe0"/></linearGradient></defs>'
        '<rect width="512" height="512" rx="115" fill="url(#tile)"/>'
        '<path d="M110 272h54l44-116 60 210 38-94h22" fill="none" stroke="#fff" stroke-width="28" '
        'stroke-linecap="round" stroke-linejoin="round"/><circle cx="394" cy="272" r="22" fill="#fff"/>')


def project_icon():
    """A trace that stops, then one reply: the same picture in every theme."""
    doc = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512" role="img" '
           'aria-labelledby="t">\n<title id="t">Internet Stability Monitor icon</title>\n' + ICON + "\n</svg>\n")
    ET.fromstring(doc)
    (OUT / "icon.svg").write_text(doc, encoding="utf-8")


# --------------------------------------------------------------------------- hero
def hero():
    def draw(t):
        rnd = random.Random(7)
        x0, x1, step = 160, 604, 12
        gap_a, gap_b = 364, 520                 # last point before the drop, first after
        yi, yr = 254, 362                       # internet and router trace baselines
        inet, router = [], []
        for x in range(x0, x1 + 1, step):
            y = yi + rnd.uniform(-4, 4)
            if 220 <= x <= 292:
                y -= 48 * math.sin(math.pi * (x - 220) / 72)
            inet.append((x, y))
            router.append((x, yr + rnd.uniform(-1.6, 1.6)))
        before = [p for p in inet if p[0] <= gap_a]
        after = [p for p in inet if p[0] >= gap_b]
        spike = [p for p in inet if 220 <= p[0] <= 292]
        xs = list(range(gap_a + 26, gap_b - 16, 26))
        bl, br = gap_a + 8, gap_b - 8
        mid = (bl + br) / 2
        tr = 'fill="none" stroke-linejoin="round" stroke-linecap="round" stroke-width='
        for fg, label in (("ink", "Hero title"), ("muted", "Hero sentence"), ("isp", "Internet label"),
                          ("local", "Router label"), ("degraded", "Spike label"), ("outage", "Outage label")):
            use_text(t, fg, "card", f"{label} on card")
        band = mix(t["outage"], t["card"], .08)
        use_text(t, "local", band, "answers on outage band")
        return "\n".join([
            f'<g transform="translate(28 30) scale({76/512:.5f})">{ICON}</g>',
            text(t, 124, 64, "Internet Stability Monitor", 32, "ink", 500, bold=True),
            text(t, 124, 97, "Is it your network, or your ISP?", 24, "muted", 500),
            f'<rect x="{bl}" y="196" width="{br-bl}" height="196" rx="14" fill="{band}"/>',
            text(t, mid, 182, "Outage", 24, "outage", br - bl + 40, bold=True, anchor="middle"),
            text(t, 256, 182, "Spike", 24, "degraded", 100, bold=True, anchor="middle"),
            f'<polyline {tr}"3.5" stroke="{t["isp"]}" points="{pts(before)}"/>',
            f'<polyline {tr}"4.5" stroke="{t["degraded"]}" points="{pts(spike)}"/>',
            "".join(cross(x, yi, t["outage"], .8) for x in xs),
            f'<polyline {tr}"3.5" stroke="{t["isp"]}" points="{pts(after)}"/>',
            f'<polyline {tr}"3.5" stroke="{t["local"]}" points="{pts(router)}"/>',
            text(t, mid, 336, "answers", 22, "local", br - bl - 16, bold=True, anchor="middle"),
            # The cover hides what has not been measured yet. It has no width in the static frame.
            f'<rect class="cover" x="{x0-8}" y="150" width="{x1-x0+26}" height="250" fill="{t["card"]}" transform="scale(0 1)"/>',
            text(t, 28, yi + 9, "Internet", 26, "isp", x0 - 36, bold=True),
            text(t, 28, yr + 9, "Router", 26, "local", x0 - 36, bold=True),
            f'<g class="verdict"><path d="M{mid:g} 392v18" stroke="{t["isp"]}" stroke-width="2.5"/>',
            chip(t, mid, 432, "Verdict: ISP", "isp", 24, 44) + "</g>",
        ])

    css = ("@keyframes draw{from{transform:scaleX(1)}to{transform:scaleX(0)}}"
           "@keyframes show{from{opacity:0}to{opacity:1}}"
           ".cover{transform:scaleX(0);transform-box:fill-box;transform-origin:right;animation:draw 5s cubic-bezier(.3,.5,.4,1) .4s backwards}"
           ".verdict{animation:show .7s ease-out 4.6s backwards}"
           "@media (prefers-reduced-motion:reduce){.cover,.verdict{animation:none}}")
    svg("hero", 640, 476, "Internet Stability Monitor",
        "Is it your network, or your ISP? Two latency traces. The internet trace spikes, then stops answering for "
        "several rounds, marked as failed probes in an outage band, while the router keeps answering. The verdict is ISP.",
        draw, css)


# --------------------------------------------------------------------------- icons (64 x 64 grid)
S = 'fill="none" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"'


def ico_laptop(t, c):
    return (f'<g {S} stroke="{t[c]}"><rect x="13" y="16" width="38" height="25" rx="3"/>'
            f'<path d="M7 47h50"/><path d="M19 33l5-4 4 3 5-8 4 5 5-2" stroke-width="2"/></g>')


def ico_router(t, c):
    return (f'<g {S} stroke="{t[c]}"><rect x="9" y="31" width="46" height="17" rx="4"/>'
            f'<path d="M19 31l-4-14M45 31l4-14"/></g><circle cx="19" cy="39.5" r="2" fill="{t[c]}"/>'
            f'<circle cx="27" cy="39.5" r="2" fill="{t[c]}"/>')


def ico_isp(t, c):
    return (f'<g {S} stroke="{t[c]}"><rect x="16" y="9" width="32" height="46" rx="4"/>'
            f'<path d="M16 24h32M16 39h32M23 16.5h10M23 31.5h10M23 46.5h10"/></g>')


def ico_globe(t, c):
    return (f'<g {S} stroke="{t[c]}"><circle cx="32" cy="32" r="21"/><ellipse cx="32" cy="32" rx="9" ry="21"/>'
            f'<path d="M11 32h42M15 21h34M15 43h34"/></g>')


def tile(t, x, y, glyph, colour, size=72):
    sc = size / 64
    return (f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="{16*sc:g}" fill="{mix(t[colour], t["card"], .16)}"/>'
            f'<g transform="translate({x} {y}) scale({sc:g})">{glyph(t, colour)}</g>')


# --------------------------------------------------------------------------- local or ISP explainer
def explainer():
    def draw(t):
        b = []
        for x0, label, c in ((16, "Local network", "local"), (328, "ISP / internet", "isp")):
            pill = mix(t[c], t["card"], .14)
            use_text(t, c, pill, f"{label} on its pill")
            b.append(f'<rect x="{x0}" y="16" width="296" height="44" rx="22" fill="{pill}"/>')
            b.append(text(t, x0 + 148, 46, label, 24, c, 276, bold=True, anchor="middle"))
        use_text(t, "ink", "card", "node names on card")
        for cx, name, glyph, c in ((90, "Monitor", ico_laptop, "local"), (238, "Router", ico_router, "local"),
                                   (402, "ISP", ico_isp, "isp"), (550, "Internet", ico_globe, "isp")):
            b.append(tile(t, cx - 36, 78, glyph, c))
            b.append(text(t, cx, 184, name, 24, "ink", 140, bold=True, anchor="middle"))

        def arrow(y, xe, c):
            return (f'<circle cx="90" cy="{y}" r="5.5" fill="{t[c]}"/>'
                    f'<path d="M90 {y}H{xe-3}" stroke="{t[c]}" stroke-width="3" stroke-linecap="round"/>'
                    f'<path d="M{xe-13} {y-7}l10 7-10 7" fill="none" stroke="{t[c]}" stroke-width="3" '
                    f'stroke-linecap="round" stroke-linejoin="round"/>')
        use_text(t, "local", "card", "local label on card")
        use_text(t, "isp", "card", "isp label on card")
        b.append(arrow(232, 238, "local"))
        b.append(text(t, 256, 240, "ping the router", 22, "local", 624 - 256, bold=True))
        b.append(arrow(282, 550, "isp"))
        b.append(text(t, 80, 322, "ping 1.1.1.1, 8.8.8.8, 9.9.9.9", 22, "isp", 544, bold=True))
        b.append(text(t, 80, 350, "time DNS and HTTP", 22, "isp", 544, bold=True))
        use_text(t, "muted", "card", "column heads on card")
        for x, h in ((36, "Router"), (214, "Internet"), (400, "Verdict")):
            b.append(text(t, x, 404, h, 22, "muted", 170, bold=True))
        row = mix(t["ink"], t["card"], .06)
        use_text(t, "ink", row, "row text on row tint")
        rows = [(("healthy", "answers", check), ("healthy", "answers", check), ("All good", "healthy")),
                (("healthy", "answers", check), ("outage", "no reply", cross), ("ISP", "isp")),
                (("outage", "no reply", cross), ("muted", "can't tell", None), ("Local network", "local"))]
        for i, (r, n, (vt, vc)) in enumerate(rows):
            y = 420 + i * 66
            b.append(f'<rect x="16" y="{y}" width="608" height="56" rx="14" fill="{row}"/>')
            for x, (c, word, mark) in ((36, r), (214, n)):
                b.append(mark(x + 9, y + 28, t[c], .9) if mark else
                         f'<path d="M{x+2} {y+28}h14" stroke="{t["muted"]}" stroke-width="3" stroke-linecap="round"/>')
                b.append(text(t, x + 30, y + 36, word, 22, "ink", 400 - x - 30 - 12 if x == 214 else 214 - x - 30 - 8))
            w = est(vt, 22, True) + 30
            b.append(chip(t, 400 + w / 2, y + 28, vt, vc))
            assert 400 + w <= 616, vt
        return "\n".join(b)

    svg("local-or-isp", 640, 638, "Local network or ISP?",
        "The monitor pings the router, and pings 1.1.1.1, 8.8.8.8 and 9.9.9.9 and times DNS and HTTP on the "
        "internet side. Router and internet answer: all good. Router answers, internet does not: ISP. Router "
        "does not answer: local network, and the internet cannot be judged.", draw)


# --------------------------------------------------------------------------- architecture
def architecture():
    W, L, R, BW, FULL = 640, 40, 330, 270, 560   # card width, left and right column, column and full box width

    def draw(t):
        box_bg = mix(t["ink"], t["card"], .05)
        hub_bg = mix(t["local"], t["card"], .12)
        for fg, bg, label in (("ink", box_bg, "box text on box"), ("muted", box_bg, "box captions on box"),
                              ("ink", hub_bg, "Prometheus title"), ("muted", hub_bg, "Prometheus captions"),
                              ("muted", "card", "captions on card"), ("ink", "card", "names on card")):
            use_text(t, fg, bg, label)

        def box(x, y, w, h, title, port, lines, bg=box_bg, edge="line"):
            s = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="{bg}" stroke="{t[edge]}" stroke-width="1.5"/>'
                 + text(t, x + 20, y + 38, title, 24, "ink", w - 40 - est(port, 22, mono=True), bold=True)
                 + text(t, x + w - 20, y + 38, port, 22, "muted", 90, mono=True, anchor="end"))
            return s + "".join(text(t, x + 20, y + 72 + j * 28, ln, 22, "muted", w - 30) for j, ln in enumerate(lines))

        def down(x, y0, y1):
            return (f'<path d="M{x} {y0}V{y1-2}M{x-8} {y1-10}l8 8 8-8" fill="none" stroke="{t["muted"]}" stroke-width="2.2" '
                    f'stroke-linecap="round" stroke-linejoin="round"/>')

        return "\n".join([
            text(t, L + BW / 2, 48, "Router and internet", 24, "ink", BW, bold=True, anchor="middle"),
            text(t, R + BW / 2, 48, "Your devices", 24, "ink", BW, bold=True, anchor="middle"),
            down(L + BW / 2, 62, 134), down(R + BW / 2, 62, 134),
            f'<rect x="20" y="98" width="600" height="554" rx="24" fill="none" stroke="{t["line"]}" stroke-width="2"/>',
            box(L, 136, BW, 122, "Monitor", ":8000", ["ping, DNS, HTTP,", "trace, speed test"]),
            box(R, 136, BW, 122, "Scanner", ":8001", ["nmap, mDNS,", "SSDP, DHCP"]),
            down(L + BW / 2, 258, 296), down(R + BW / 2, 258, 296),
            box(L, 298, FULL, 122, "Prometheus", ":9090", ["reads both every 15 s, keeps 30 days;", "its rules decide: network or ISP"], hub_bg, "local"),
            down(L + BW / 2, 420, 458), down(R + BW / 2, 420, 458),
            box(L, 460, BW, 94, "Grafana", ":3000", ["the dashboard"]),
            box(R, 460, BW, 94, "Web page", ":8080", ["status, settings"]),
            box(L, 572, FULL, 58, "Volume", "/data", []),
            text(t, L + 128, 610, "metrics, outage log", 22, "muted", 320),
            text(t, W / 2, 686, "One container; supervisord runs all five", 22, "muted", 600, anchor="middle"),
        ])

    svg("architecture", W, 712, "How it runs",
        "One Docker container. supervisord runs five programs. The monitor (port 8000) probes the router and the internet "
        "with ping, DNS, HTTP, a trace and a speed test. The scanner (port 8001) finds devices with nmap, mDNS, SSDP and DHCP. "
        "Prometheus (port 9090) reads both every 15 seconds, keeps 30 days, and its rules decide whether a fault is in the local "
        "network or at the ISP. Grafana (port 3000) shows the dashboard and a small web page (port 8080) shows status and "
        "settings; both read Prometheus. Metrics and the outage log live in the volume at /data.", draw)


# --------------------------------------------------------------------------- tokens.json
def write_tokens():
    bad = {k: v for k, v in TEXT_PAIRS.items() if v < 4.5}
    assert not bad, f"text contrast below 4.5:1: {bad}"
    doc = {
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "conditions": "WCAG 2.x relative-luminance contrast of every text colour against the opaque surface it is "
                      "drawn on (diagram card, tint, pill or chip), per theme; every pair must be >= 4.5",
        "source": "docs/assets/build_assets.py (computed while drawing the SVGs in docs/assets/)",
        "tokens": {k: {"role": ROLES.get(k, ""), **{m: TOKENS[m][k] for m in TOKENS}} for k in TOKENS["light"]},
        "text_contrast": {m: {label: r for (mm, label), r in sorted(TEXT_PAIRS.items()) if mm == m} for m in TOKENS},
    }
    (OUT / "tokens.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.svg"):      # every SVG here is generated; drop ones no longer drawn
        old.unlink()
    project_icon(); hero(); explainer(); architecture()
    write_tokens()
    print(f"{len(list(OUT.glob('*.svg')))} SVGs, min text contrast "
          f"{min(TEXT_PAIRS.values())}:1 -> {OUT}")
