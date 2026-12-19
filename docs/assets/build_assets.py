"""Writes every README image to docs/assets/ as <name>-light.svg and <name>-dark.svg, and the
contrast measurements of their text to docs/assets/tokens.json.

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
  - the only animation is a pulse that is invisible in the static frame and off under
    prefers-reduced-motion.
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
SANS = "system-ui,-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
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


# --------------------------------------------------------------------------- hero
def hero():
    def draw(t):
        rnd = random.Random(7)
        x0, x1, step = 168, 612, 18
        gap_a, gap_b = 372, 528                 # last point before the drop, first after
        yi, yr = 122, 236                       # internet and router trace baselines
        inet, router = [], []
        for x in range(x0, x1 + 1, step):
            y = yi + rnd.uniform(-3, 3)
            if 228 <= x <= 300:
                y -= 46 * math.sin(math.pi * (x - 228) / 72)
            inet.append((x, y))
            router.append((x, yr + rnd.uniform(-1.2, 1.2)))
        before = [p for p in inet if p[0] <= gap_a]
        after = [p for p in inet if p[0] >= gap_b]
        spike = [p for p in inet if 228 <= p[0] <= 300]
        xs = list(range(gap_a + step, gap_b, step))
        bl, br = gap_a + 8, gap_b - 8
        mid = (bl + br) / 2
        tr = 'fill="none" stroke-linejoin="round" stroke-linecap="round" stroke-width='
        use_text(t, "isp", "card", "Internet label on card")
        use_text(t, "local", "card", "Router label on card")
        use_text(t, "degraded", "card", "Spike label on card")
        use_text(t, "outage", "card", "Outage label on card")
        band = mix(t["outage"], t["card"], .07)
        use_text(t, "outage", band, "no reply on outage band")
        use_text(t, "local", band, "answers on outage band")
        return "\n".join([
            f'<rect x="{bl}" y="74" width="{br-bl}" height="196" rx="12" fill="{band}"/>',
            text(t, mid, 58, "Outage", 24, "outage", br - bl + 40, bold=True, anchor="middle"),
            text(t, 264, 58, "Spike", 24, "degraded", 100, bold=True, anchor="middle"),
            text(t, 24, yi + 9, "Internet", 26, "isp", x0 - 34, bold=True),
            text(t, 24, yr + 9, "Router", 26, "local", x0 - 34, bold=True),
            f'<polyline {tr}"3" stroke="{t["isp"]}" points="{pts(before)}"/>',
            f'<polyline {tr}"4" stroke="{t["degraded"]}" points="{pts(spike)}"/>',
            "".join(cross(x, yi, t["outage"], .7) for x in xs),
            text(t, mid, 168, "no reply", 22, "outage", br - bl - 16, bold=True, anchor="middle"),
            f'<polyline {tr}"3" stroke="{t["isp"]}" points="{pts(after)}"/>',
            f'<polyline {tr}"3" stroke="{t["local"]}" points="{pts(router)}"/>',
            text(t, mid, 212, "answers", 22, "local", br - bl - 16, bold=True, anchor="middle"),
            # live dots: the ring is invisible in the static frame and pulses only when motion is allowed
            "".join(f'<circle class="ring" cx="{x1}" cy="{y:.1f}" r="6" fill="{c}" opacity="0"/>'
                    f'<circle cx="{x1}" cy="{y:.1f}" r="6" fill="{c}"/>'
                    for y, c in ((after[-1][1], t["isp"]), (router[-1][1], t["local"]))),
            f'<path d="M{mid:g} 270v20" stroke="{t["isp"]}" stroke-width="2.5"/>',
            chip(t, mid, 312, "Verdict: ISP", "isp", 24, 44),
        ])

    css = ("@keyframes pulse{from{opacity:.5;transform:scale(1)}to{opacity:0;transform:scale(3.2)}}"
           ".ring{transform-box:fill-box;transform-origin:center;animation:pulse 2.4s ease-out infinite}"
           "@media (prefers-reduced-motion:reduce){.ring{animation:none}}")
    svg("hero", 640, 352, "Internet Stability Monitor",
        "Two latency traces, one for the internet and one for the router. The internet trace spikes, then "
        "stops answering for several rounds, marked as failed probes in an outage band, while the router "
        "keeps answering. The verdict is ISP.", draw, css)


# --------------------------------------------------------------------------- icons (64 x 64 grid)
S = 'fill="none" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"'
S3 = S.replace('2.6', '3.2')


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


def ico_trace(t, c):
    return (f'<g {S} stroke="{t[c]}"><path d="M8 38l5-3 4 4 4-15 4 13 4-2"/><path d="M46 37l4-3 6 2"/></g>'
            + cross(37.5, 36, t["outage"], .45))


def ico_timer(t, c):
    return (f'<g {S} stroke="{t[c]}"><circle cx="32" cy="36" r="17"/><path d="M27 12h10M32 12v7M32 36l7-8"/>'
            f'<path d="M47 19l3-3"/></g>')


def ico_path(t, c):
    return (f'<path d="M14 44L27 24 40 40 52 20" {S} stroke="{t[c]}"/>'
            f'<circle cx="14" cy="44" r="5.5" fill="{t["local"]}"/><circle cx="27" cy="24" r="5.5" fill="{t["local"]}"/>'
            f'<circle cx="40" cy="40" r="5.5" fill="{t["isp"]}"/><circle cx="52" cy="20" r="5.5" fill="{t["isp"]}"/>')


def ico_gauge(t, c):
    def arc(a0, a1, col):
        r, cx, cy = 20, 32, 42
        p = lambda a: (cx + r * math.cos(math.radians(a)), cy - r * math.sin(math.radians(a)))
        (xa, ya), (xb, yb) = p(a0), p(a1)
        return f'<path d="M{xa:.1f} {ya:.1f}A{r} {r} 0 0 1 {xb:.1f} {yb:.1f}" fill="none" stroke-width="4.5" stroke="{t[col]}"/>'
    return (arc(180, 124, "healthy") + arc(118, 62, "degraded") + arc(56, 0, "outage")
            + f'<path d="M32 42l9-11" {S} stroke="{t[c]}"/><circle cx="32" cy="42" r="3.2" fill="{t[c]}"/>')


def ico_devices(t, c):
    out = ""
    for i, (x, y) in enumerate([(16, 22), (32, 22), (48, 22), (16, 42), (32, 42), (48, 42)]):
        out += (f'<circle cx="{x}" cy="{y}" r="5.5" fill="none" stroke="{t[c]}" stroke-width="2.6"/>' if i == 5
                else f'<circle cx="{x}" cy="{y}" r="6" fill="{t[c]}"/>')
    return out


def ico_bell(t, c):
    return (f'<g {S} stroke="{t[c]}"><path d="M18 42V30a14 14 0 0 1 28 0v12l4 5H14z"/><path d="M27 52a5 5 0 0 0 10 0"/></g>'
            f'<circle cx="46" cy="16" r="6" fill="{t["outage"]}"/>')


def ico_download(t, c):
    return f'<g {S3} stroke="{t[c]}"><path d="M32 12v26M21 28l11 11 11-11M15 48h34"/></g>'


def ico_grid(t, c):
    return "".join(f'<rect x="{x}" y="{y}" width="16" height="16" rx="4" fill="{t[col]}"/>'
                   for (x, y), col in zip([(14, 14), (34, 14), (14, 34), (34, 34)],
                                          ["local", "isp", "healthy", "degraded"]))


def ico_split(t, c):
    return (f'<path d="M32 12a20 20 0 0 0 0 40z" fill="{t["local"]}"/>'
            f'<path d="M32 12a20 20 0 0 1 0 40z" fill="{t["isp"]}"/>')


def ico_window(t, c):
    return (f'<g {S} stroke="{t[c]}"><rect x="10" y="14" width="44" height="36" rx="5"/><path d="M10 23h44"/>'
            f'<path d="M17 42l8-9 6 5 9-11 8 9" stroke-width="2.2"/></g>')


def ico_box(t, c):
    return (f'<g {S} stroke="{t[c]}"><path d="M32 10l20 10v24L32 54 12 44V20z"/><path d="M12 20l20 10 20-10M32 30v24"/></g>')


def ico_sliders(t, c):
    return (f'<g {S} stroke="{t[c]}"><path d="M14 20h36M14 32h36M14 44h36"/></g>'
            + "".join(f'<circle cx="{x}" cy="{y}" r="5" fill="{t[c]}"/>'
                      for x, y in ((24, 20), (42, 32), (30, 44))))


def ico_shield(t, c):
    return (f'<g {S} stroke="{t[c]}"><path d="M32 10l18 7v13c0 12-8 20-18 24-10-4-18-12-18-24V17z"/>'
            f'<path d="M25 32l5 5 9-10" stroke-width="3"/></g>')


def ico_wrench(t, c):
    return (f'<g {S3} stroke="{t[c]}"><path d="M40 14a10 10 0 0 0-11 13L14 42a4 4 0 0 0 6 6l15-15'
            f'a10 10 0 0 0 13-11l-6 6-6-2-2-6z"/></g>')


def ico_tick(t, c):
    return f'<g {S3} stroke="{t[c]}"><circle cx="32" cy="32" r="20"/><path d="M23 32l6 6 12-13"/></g>'


def ico_doc(t, c):
    return (f'<g {S} stroke="{t[c]}"><path d="M18 10h20l10 10v34H18z"/><path d="M38 10v10h10M24 32h16M24 41h16"/></g>')


def icon(name, glyph, colour, label, chip_pad=0):
    """A 64 x 64 tile in a tint of its meaning colour (opaque, mixed against the page),
    plus chip_pad units of transparent space on the right when it sits before heading text."""
    w = 64 + chip_pad

    def draw(t):
        base = t["ink"] if colour == "ink" else t[colour]
        tint = mix(base, t["page"], .07 if colour == "ink" else .16)
        return (f'<rect width="64" height="64" rx="16" fill="{tint}"/>' + glyph(t, colour))
    svg(name, w, 64, label, f"{label} icon", draw, card=False)


FEATURES = [  # file name, glyph, meaning colour
    ("feature-latency", ico_trace, "ink"), ("feature-timing", ico_timer, "ink"),
    ("feature-path", ico_path, "ink"), ("feature-speed", ico_gauge, "ink"),
    ("feature-devices", ico_devices, "local"), ("feature-outages", ico_bell, "ink"),
]
SECTIONS = [  # file name, glyph, meaning colour (green = get going, blue = your side, orange = caution, red = problems)
    ("section-install", ico_download, "healthy"), ("section-features", ico_grid, "ink"),
    ("section-verdict", ico_split, "ink"), ("section-screens", ico_window, "ink"),
    ("section-how", ico_box, "local"), ("section-settings", ico_sliders, "local"),
    ("section-security", ico_shield, "degraded"), ("section-trouble", ico_wrench, "outage"),
    ("section-tests", ico_tick, "healthy"), ("section-license", ico_doc, "ink"),
]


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
    W, BW, BH, CX = 640, 270, 140, (36, 334)
    RY = (78, 246, 414)

    def draw(t):
        box_bg = mix(t["ink"], t["card"], .05)
        use_text(t, "ink", box_bg, "box text on box")
        use_text(t, "muted", box_bg, "box captions on box")
        use_text(t, "muted", "card", "container caption on card")
        pill = mix(t["ink"], box_bg, .1)
        use_text(t, "ink", pill, "port on port pill")
        use_text(t, "page", "ink", "Grafana port on primary pill")

        def box(col, row, title, port, lines, primary=False):
            x, y = CX[col], RY[row]
            pw = est(port, 22, mono=True) + 24
            s = (f'<rect x="{x}" y="{y}" width="{BW}" height="{BH}" rx="14" fill="{box_bg}" '
                 f'stroke="{t["ink"] if primary else t["line"]}" stroke-width="{2 if primary else 1.5}"/>'
                 + text(t, x + 18, y + 36, title, 24, "ink", BW - 36, bold=True)
                 + f'<rect x="{x+16}" y="{y+48}" width="{pw:g}" height="30" rx="15" fill="{t["ink"] if primary else pill}"/>'
                 + text(t, x + 16 + pw / 2, y + 70, port, 22, "page" if primary else "ink",
                        pw, mono=True, anchor="middle"))
            for j, ln in enumerate(lines):
                s += text(t, x + 18, y + 104 + j * 26, ln, 22, "muted", BW - 30)
            return s

        def arr(d, x, y, horizontal=True):
            """Line d ending at (x, y), with a chevron pointing right (or down)."""
            head = f'M{x-8} {y-8}l8 8-8 8' if horizontal else f'M{x-8} {y-8}l8 8 8-8'
            return (f'<path d="{d}" fill="none" stroke="{t["muted"]}" stroke-width="2.2"/>'
                    f'<path d="{head}" fill="none" stroke="{t["muted"]}" stroke-width="2.2" '
                    f'stroke-linecap="round" stroke-linejoin="round"/>')
        mid_gap = (CX[0] + BW + CX[1]) / 2
        return "\n".join([
            text(t, 24, 44, "One container, five programs (supervisord)", 22, "muted", W - 48, bold=True),
            f'<rect x="16" y="60" width="{W-32}" height="{RY[2]+BH+18-60}" rx="18" fill="none" stroke="{t["muted"]}" '
            f'stroke-width="1.5" stroke-dasharray="6 6"/>',
            box(0, 0, "Monitor", ":8000", ["ping, DNS, HTTP,", "path, speed test"]),
            box(1, 0, "Prometheus", ":9090", ["scrapes every 15 s", "keeps 30 days"]),
            box(0, 1, "Network scan", ":8001", ["devices, open ports"]),
            box(1, 1, "Grafana", ":3000", ["the dashboard:", "open this one"], primary=True),
            box(0, 2, "Settings page", ":8080", ["edits .env, restarts", "what changed"]),
            box(1, 2, "Data volume", "/data", ["history, outage log"]),
            arr(f"M{CX[0]+BW} {RY[0]+50}H{CX[1]}", CX[1], RY[0] + 50),
            arr(f"M{CX[0]+BW} {RY[1]+70}H{mid_gap}V{RY[0]+110}H{CX[1]}", CX[1], RY[0] + 110),
            arr(f"M{CX[1]+BW/2} {RY[0]+BH}V{RY[1]}", CX[1] + BW / 2, RY[1], horizontal=False),
        ])

    svg("architecture", W, RY[2] + BH + 52, "How it runs",
        "One Docker container. supervisord runs five programs: the monitor (ping, DNS, HTTP, path and speed "
        "test, metrics on port 8000) and the network scan (devices and open ports, port 8001) feed Prometheus "
        "(port 9090, scrapes every 15 seconds, keeps 30 days), which feeds Grafana (the dashboard, port 3000). "
        "The settings page (port 8080) edits .env and restarts what changed. History and the outage log live "
        "in the data volume at /data.", draw)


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
    hero(); explainer(); architecture()
    for name, glyph, colour in FEATURES + SECTIONS:
        icon(name, glyph, colour, name.split("-", 1)[1].capitalize(), chip_pad=14 if name.startswith("section") else 0)
    write_tokens()
    print(f"{len(list(OUT.glob('*.svg')))} SVGs, min text contrast "
          f"{min(TEXT_PAIRS.values())}:1 -> {OUT}")
