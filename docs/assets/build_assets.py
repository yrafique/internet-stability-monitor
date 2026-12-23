"""Writes the README's drawn images to docs/assets/, the project icon as icon.svg, and the contrast
measurements of all their text to docs/assets/tokens.json.

Run from the repo root: python3 docs/assets/build_assets.py [output dir, default: this script's folder]
event-log.jsonl (real output, see docs/development.md) is read from this folder.

Each picture is written four times: <name>-light, <name>-dark, and <name>-phone-light, <name>-phone-dark for
columns under 600 px, picked by <picture media>. Rules that keep them the same in Chromium, WebKit and Firefox:
  - every picture sits on its own opaque card, so it never depends on the page colour;
  - fonts are a system stack (no web fonts); no text sits on a line;
  - every text run is checked against the room it has with a deliberately wide width estimate
    (DejaVu Sans, the widest common fallback), so a font swap cannot make it overflow;
  - wide pictures are 1280 units with text of 20 units or more (13 px in GitHub's 830 px column), phone
    pictures 640 units with text of 21 or more (about 12 px on a 390 px phone);
  - only the hero moves: the trace is drawn once and the pin lands, then two probe dots repeat slowly.
    Without animation, and with prefers-reduced-motion, it is the finished picture.
"""
import json
import math
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE

# Same colour language as the app: blue is your side, violet the ISP's, green healthy, red an outage.
TOKENS = {
    "light": dict(page="#ffffff", card="#f3f6fa", card2="#e3e9f1", plate="#ffffff", line="#d5dce5", ink="#14181f", muted="#55606d",
                  healthy="#1a7431", degraded="#8a5800", outage="#c81e30", local="#005fc7", isp="#8239b8",
                  on="#ffffff", trace="#0a84ff", ghost="#aab4c0", shadow="#20344f", shade=".16"),
    "dark": dict(page="#0d1117", card="#171d27", card2="#0c1017", plate="#212936", line="#364050", ink="#f0f4f9", muted="#a5b0bd",
                 healthy="#73bf69", degraded="#ff9830", outage="#ff6472", local="#5aabff", isp="#c793e6",
                 on="#0d1117", trace="#0a84ff", ghost="#566273", shadow="#000000", shade=".5"),
}
ROLES = dict(ink="primary text", muted="secondary text", healthy="up / all good", degraded="unknown, waiting",
             outage="down, failed probe", local="your side: monitor, WiFi, LAN, router", isp="their side: ISP and internet",
             trace="the live signal, project accent", ghost="replies that never came")
SANS = "-apple-system,BlinkMacSystemFont,'SF Pro Display','Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
EASE = "cubic-bezier(.22,1,.36,1)"
MIN_TEXT = {1280: 20, 640: 21}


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
NARROW, WIDE = set("iljtfr.,:;'’!|() "), set("mwMWGOQDHNU@%")


def est(s, size, bold=False, mono=False):
    if mono:
        return len(s) * 0.61 * size
    w = sum(0.34 if c in NARROW else 0.86 if c in WIDE else 0.7 if c.isupper() or c.isdigit() else 0.6 for c in s)
    return w * size * (1.07 if bold else 1.0)


def text(t, x, y, s, size, fill, room, bold=False, mono=False, anchor="start", weight=None, on="card", length=0):
    """A text run that must fit in `room` units and read on the surface `on`; fails the build if it might not.
    length: fixed width, so a wide fallback font is squeezed instead of overflowing."""
    assert size >= MIN_TEXT[t["w"]], f"{s!r}: {size} < {MIN_TEXT[t['w']]}"
    w = length or est(s, size, bold, mono)
    assert w <= room, f"{s!r} needs ~{w:.0f} units, has {room:.0f}"
    use_text(t, fill, on, f"{fill} on {on}")
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (f'<text x="{x:g}" y="{y:g}" font-family="{MONO if mono else SANS}" font-size="{size}" '
            f'font-weight="{weight or (700 if bold else 500)}" fill="{t[fill]}"'
            + (f' textLength="{length}" lengthAdjust="spacingAndGlyphs"' if length else "")
            + (f' letter-spacing="{-size * (.032 if size >= 60 else .018):g}"' if size >= 30 else "")
            + (f' text-anchor="{anchor}"' if anchor != "start" else "") + f' xml:space="preserve">{s}</text>')


def svg(name, title, desc, draw, sizes, css=""):
    """draw(t, w, h) -> body, once per theme and layout. sizes: {"": (w, h), "-phone": (w, h)}"""
    for layout, (w, h) in sizes.items():
        for mode, base in TOKENS.items():
            t = dict(base, mode=mode, w=w)
            body = draw(t, w, h)
            style = f"<style>{css}</style>\n" if css else ""
            defs = (f'<defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop stop-color="{t["card"]}"/>'
                    f'<stop offset="1" stop-color="{t["card2"]}"/></linearGradient>'
                    f'<filter id="sh" x="-20%" y="-20%" width="140%" height="160%"><feDropShadow dx="0" dy="10" stdDeviation="14" '
                    f'flood-color="{t["shadow"]}" flood-opacity="{t["shade"]}"/></filter></defs>\n')
            doc = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
                   f'role="img" aria-labelledby="t d">\n<title id="t">{title}</title>\n<desc id="d">{desc}</desc>\n{style}{defs}'
                   f'<rect x="1" y="1" width="{w-2}" height="{h-2}" rx="28" fill="url(#bg)" stroke="{t["line"]}" stroke-width="1.5"/>\n'
                   f"{body}\n</svg>\n")
            ET.fromstring(doc)  # must be well-formed XML: browsers show nothing for a broken SVG
            (OUT / f"{name}{layout}-{mode}.svg").write_text(doc, encoding="utf-8")


def pts(points):
    return " ".join(f"{x:g},{y:.1f}" for x, y in points)


def plate(t, x, y, w, h, fill="plate", rx=20, edge="line", shadow=True):
    """A raised surface: soft shadow, hairline edge."""
    return (f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx}" fill="{t.get(fill, fill)}" stroke="{t.get(edge, edge)}" '
            f'stroke-width="1.5"{" filter=" + chr(34) + "url(#sh)" + chr(34) if shadow else ""}/>')


def check(x, y, c, s=1.0):
    return (f'<path d="M{x-7*s:g} {y:g}l{5*s:g} {5*s:g} {10*s:g}-{11*s:g}" fill="none" stroke="{c}" '
            f'stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')


def cross(x, y, c, s=1.0):
    d = 6 * s
    return (f'<path d="M{x-d:g} {y-d:g}l{2*d:g} {2*d:g}M{x+d:g} {y-d:g}l-{2*d:g} {2*d:g}" '
            f'fill="none" stroke="{c}" stroke-width="3" stroke-linecap="round"/>')


def chip(t, cx, cy, label, colour, size=22, h=40):
    w = est(label, size, bold=True) + 30
    return (f'<rect x="{cx-w/2:g}" y="{cy-h/2:g}" width="{w:g}" height="{h}" rx="{h/2:g}" fill="{t[colour]}"/>'
            + text(t, cx, cy + size * 0.36, label, size, "on", w - 20, bold=True, anchor="middle", on=colour))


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
def pulses(x0, x1, base, beats):
    """A trace from x0 to x1: flat, with one blip per (centre, height) in beats."""
    points = []
    for i in range(int((x1 - x0) / 2) + 1):
        x = x0 + 2 * i
        y = base - sum(a * math.exp(-((x - c) / 6.5) ** 2) - .34 * a * math.exp(-((x - c - 15) / 6.5) ** 2) for c, a in beats)
        points.append((x, y))
    return pts(points)


def router(t, cx, base):
    """The box in the middle. Left light: your side answers. Right light: the line to the ISP is dead."""
    dark = t["mode"] == "dark"
    top, face = ("#3a4557", "#2a3342") if dark else ("#ffffff", "#e6ebf2")
    edge = "#4c586b" if dark else "#c3ccd8"
    return "".join([
        f'<ellipse cx="{cx}" cy="{base+48}" rx="96" ry="13" fill="{t["shadow"]}" opacity="{.55 if dark else .2}" filter="url(#soft)"/>',
        "".join(f'<path d="M{cx+s*48} {base-30}L{cx+s*66} {base-120}" stroke="{edge}" stroke-width="9" stroke-linecap="round"/>'
                f'<path d="M{cx+s*48-1.5} {base-30}L{cx+s*66-1.5} {base-120}" stroke="{top}" stroke-width="4" stroke-linecap="round"/>' for s in (-1, 1)),
        f'<linearGradient id="body" x1="0" y1="0" x2="0" y2="1"><stop stop-color="{top}"/><stop offset="1" stop-color="{face}"/></linearGradient>',
        f'<rect x="{cx-86}" y="{base-38}" width="172" height="78" rx="22" fill="url(#body)" stroke="{edge}" stroke-width="1.5" filter="url(#sh)"/>',
        f'<path d="M{cx-64} {base-36.5}H{cx+64}" stroke="#fff" stroke-opacity="{.22 if dark else .9}" stroke-width="1.5"/>',
        f'<circle cx="{cx-52}" cy="{base+1}" r="13" fill="{t["trace"]}" opacity=".25"/><circle cx="{cx-52}" cy="{base+1}" r="6.5" fill="{t["trace"]}"/>',
        "".join(f'<path d="M{cx+d} {base-7}v16" stroke="{edge}" stroke-width="5" stroke-linecap="round"/>' for d in (-16, 0, 16)),
        f'<circle cx="{cx+52}" cy="{base+1}" r="13" fill="{t["outage"]}" opacity=".22"/><circle cx="{cx+52}" cy="{base+1}" r="6.5" fill="{t["outage"]}"/>',
    ])


def hero():
    def draw(t, w, h):
        wide = w == 1280
        m = 72 if wide else 36
        cx = w / 2
        base = 474 if wide else 580
        top, bottom = (326, 566) if wide else (440, 660)
        lw = cx - 40 - (40 if wide else 24)                     # plate width: the router covers the seam
        lx, rx = (40 if wide else 24), cx + 40
        brk = 930 if wide else 504                              # where the replies stop
        end = w - (76 if wide else 48)
        left = [(x, 34) for x in (range(136, 540, 92) if wide else (84, 156))]
        right = [(776, 34), (846, 104)] if wide else [(440, 84)]
        l0 = lx + 30
        rnd = 'fill="none" stroke-linecap="round" stroke-linejoin="round" pathLength="1"'
        ltrace, rtrace = pulses(l0, cx - 86, base, left), pulses(cx + 86, brk, base, right)
        ghost = f'M{brk+34} {base}H{end}'
        b = [f'<defs><filter id="soft" x="-30%" y="-200%" width="160%" height="500%"><feGaussianBlur stdDeviation="8"/></filter>'
             f'<linearGradient id="pin" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#ff5a68"/><stop offset="1" stop-color="#d3172b"/></linearGradient></defs>']
        # words
        s = 52 if wide else 48
        b.append(f'<g transform="translate({m} {44 if wide else 36}) scale({s/512:.5f})">{ICON}</g>')
        b.append(text(t, m + s + 16, 79 if wide else 69, "Internet Stability Monitor", 26, "ink", 500, bold=True, weight=600))
        if wide:
            b.append(text(t, m - 5, 206, "It’s not you. It’s your ISP.", 108, "ink", 1136, bold=True, length=1076))
            b.append(text(t, m, 266, "Every outage, logged and pinned to one side of your router.", 30, "muted", 1100))
        else:
            b.append(text(t, m - 3, 178, "It’s not you.", 77, "ink", 590, bold=True))
            b.append(text(t, m - 3, 262, "It’s your ISP.", 77, "ink", 600, bold=True))
            b.append(text(t, m, 322, "Every outage, logged and pinned", 30, "muted", 580))
            b.append(text(t, m, 362, "to one side of your router.", 30, "muted", 580))
        # two sides
        b.append(plate(t, lx, top, lw, bottom - top, rx=26))
        b.append(plate(t, rx, top, lw, bottom - top, rx=26))
        for px in (lx, rx):                                      # quiet scope lines
            for gy in (base - 48, base, base + 48):
                b.append(f'<path d="M{px+1} {gy}h{lw-2}" stroke="{t["line"]}" stroke-width="1" opacity=".7"/>')
        ty = bottom + (42 if wide else 44)
        b.append(text(t, lx + 30, ty, "Your network", 24, "local", 260, bold=True, weight=600, on="card2"))
        if wide:
            b.append(text(t, lx + 30 + 172, ty, "router answers", 24, "muted", 260, on="card2"))
            b.append(text(t, rx + 72, ty, "Your ISP", 24, "isp", 160, bold=True, weight=600, on="card2"))
            b.append(text(t, rx + 72 + 116, ty, "nothing beyond the router answers", 24, "muted", 480, on="card2"))
        else:
            b.append(text(t, lx + 30, ty + 34, "router answers", 24, "muted", 260, on="card2"))
            b.append(text(t, rx + 30, ty, "Your ISP", 24, "isp", 160, bold=True, weight=600, on="card2"))
            b.append(text(t, rx + 30, ty + 34, "nothing answers", 24, "muted", 260, on="card2"))
        # the signal
        for cls, p in (("l", ltrace), ("r", rtrace)):
            b.append(f'<polyline class="{cls}" {rnd} stroke="{t["trace"]}" stroke-width="13" opacity=".16" points="{p}"/>')
            b.append(f'<polyline class="{cls}" {rnd} stroke="{t["trace"]}" stroke-width="5" points="{p}"/>')
        b.append(f'<circle cx="{l0}" cy="{base}" r="9" fill="{t["trace"]}"/>')
        b.append(f'<g class="after"><path d="{ghost}" stroke="{t["ghost"]}" stroke-width="5" stroke-linecap="round" stroke-dasharray="1 17"/></g>')
        out, lost = cx - 86 - l0, brk - (cx + 86)
        b.append(f'<circle class="go" cx="{l0}" cy="{base}" r="7" fill="{t["trace"]}" opacity="0" style="--d:{out:g}px"/>'
                 f'<circle class="lost" cx="{cx+86}" cy="{base}" r="7" fill="{t["trace"]}" opacity="0" style="--d:{lost:g}px"/>')
        b.append(router(t, cx, base))
        # the pin: its tip stands on the last point that answered
        b.append(f'<ellipse class="after" cx="{brk}" cy="{base+3}" rx="26" ry="8" fill="{t["outage"]}" opacity=".28"/>')
        py = base - 78
        b.append(f'<g class="drop"><path d="M{brk} {base}C{brk-8} {base-26} {brk-38} {py+26} {brk-38} {py}A38 38 0 1 1 {brk+38} {py}'
                 f'C{brk+38} {py+26} {brk+8} {base-26} {brk} {base}Z" fill="url(#pin)" filter="url(#sh)"/>'
                 f'<path d="M{brk-12} {py-12}l24 24M{brk+12} {py-12}l-24 24" stroke="#fff" stroke-width="7" stroke-linecap="round"/></g>')
        if wide:
            b.append(f'<g class="note">' + text(t, brk + 54, base - 98, "The break is here", 28, "ink", 290, bold=True, on="plate")
                     + text(t, brk + 54, base - 64, "3 rounds, no reply", 24, "muted", 280, on="plate") + "</g>")
        return "\n".join(b)

    css = (f"@keyframes ink{{from{{stroke-dashoffset:1}}to{{stroke-dashoffset:0}}}}@keyframes in{{from{{opacity:0}}}}"
           f"@keyframes land{{from{{opacity:0;transform:translateY(-90px)}}}}"
           "@keyframes go{0%{opacity:0;transform:none}6%{opacity:.9}40%{opacity:.9;transform:translateX(var(--d))}"
           "74%{opacity:.9;transform:none}80%,to{opacity:0;transform:none}}"
           "@keyframes lost{0%,40%{opacity:0;transform:none}46%{opacity:.9}66%{opacity:.9}76%,to{opacity:0;transform:translateX(var(--d))}}"
           ".l,.r{stroke-dasharray:1}"
           f".l{{animation:ink 1.5s {EASE} .3s backwards}}.r{{animation:ink 1.3s {EASE} 1.3s backwards}}"
           f".after{{animation:in .8s {EASE} 2.1s backwards}}.drop{{animation:land .9s {EASE} 2.2s backwards}}"
           f".note{{animation:in .8s {EASE} 2.7s backwards}}"
           ".go{animation:go 7s ease-in-out 4.5s infinite}.lost{animation:lost 7s ease-in-out 4.5s infinite}"
           "@media (prefers-reduced-motion:reduce){.l,.r,.after,.drop,.note,.go,.lost{animation:none}}")
    svg("hero", "Internet Stability Monitor",
        "It’s not you. It’s your ISP. A live signal runs from your network into the router and out the other side, spikes, and "
        "stops. A red pin marks the break on the ISP side: three rounds with no reply, while the router still answers.",
        draw, {"": (1280, 640), "-phone": (640, 774)}, css)


# --------------------------------------------------------------------------- diagrams
def arrow(t, d, colour="muted"):
    """A line along path d with a head at its end (the last segment is H or V, absolute)."""
    nums = d.replace("M", " ").replace("H", " H").replace("V", " V").split()
    x, y = (float(v) for v in nums[0].split(","))
    dx = dy = 0
    for n in nums[1:]:
        v = float(n[1:])
        if n[0] == "H":
            dx, dy, x = (1 if v > x else -1), 0, v
        else:
            dx, dy, y = 0, (1 if v > y else -1), v
    head = (f"M{x-9*dx-7*dy:g} {y-9*dy-7*dx:g}L{x:g} {y:g}L{x-9*dx+7*dy:g} {y-9*dy+7*dx:g}")
    return (f'<path d="{d}{head}" fill="none" stroke="{t[colour]}" stroke-width="2.5" stroke-linecap="round" '
            f'stroke-linejoin="round"/>')


def architecture():
    title = "Architecture"
    desc = ("One Docker container in which supervisord runs five programs. monitor.py, port 8000, sends ICMP echo to the router and to "
            "1.1.1.1, 8.8.8.8 and 9.9.9.9, times DNS and HTTPS, traces the route to 8.8.8.8 and runs the Ookla speed test. lanscan.py, "
            "port 8001, finds devices on the subnet with nmap, mDNS, SSDP and DHCP. Prometheus, port 9090, scrapes both /metrics "
            "pages every 15 seconds, and rules.yml decides the side. Grafana, port 3000, and the Flask page app.py, port 8080, query "
            "it with PromQL and serve the browser over HTTP. The volume at /data keeps 30 days of metrics and outages.jsonl.")
    mods = [("monitor.py", "30 s"), ("path.py", "10 min"), ("loadtest.py", "3 h"), ("analyzer.py", "10 min"),
            ("watchdog()", "5 s"), ("outage_logger.py", "30 s"), ("notifier.py", "opt-in")]

    def wide(t, w, h):
        b = []
        b.append(f'<rect x="436" y="92" width="816" height="610" rx="26" fill="none" stroke="{t["local"]}" stroke-width="2" opacity=".55"/>')
        b.append(text(t, 28, 62, "What it probes", 24, "ink", 270, bold=True))
        b.append(text(t, 460, 62, "One Docker container", 24, "ink", 400, bold=True))
        b.append(text(t, 460, 130, "supervisord runs five programs", 20, "muted", 400))
        A, AW, B, BW = 460, 300, 880, 348
        # outside, left
        outs = [("Your router", "GATEWAY_IP", "ICMP echo"), ("Ping targets", "1.1.1.1 8.8.8.8 9.9.9.9", "ICMP echo"),
                ("Names and sites", "3 lookups, 2 fetches", "DNS, HTTPS"), ("Route to 8.8.8.8", "hop by hop", "ICMP trace"),
                ("Ookla server", "speed, bufferbloat", "speedtest")]
        for i, (a, c, lab) in enumerate(outs):
            y = 152 + i * 70
            b.append(plate(t, 28, y, 270, 60, rx=14, shadow=False))
            b.append(text(t, 44, y + 26, a, 20, "ink", 250, bold=True, on="plate"))
            b.append(text(t, 44, y + 49, c, 20, "muted", 256, on="plate"))
            b.append(arrow(t, f"M{A-4},{y+34}H302", "local"))
            b.append(text(t, 369, y + 24, lab, 20, "ink", 138, anchor="middle"))
        b.append(plate(t, 28, 520, 270, 84, rx=14, shadow=False))
        b.append(text(t, 44, 554, "Your subnet", 20, "ink", 250, bold=True, on="plate"))
        b.append(text(t, 44, 582, "devices, open ports", 20, "muted", 250, on="plate"))
        b.append(arrow(t, f"M{A-4},562H302", "local"))
        b.append(text(t, 369, 552, "nmap", 20, "ink", 132, anchor="middle", on="card2"))
        b.append(text(t, 369, 588, "mDNS, SSDP", 20, "ink", 140, anchor="middle", on="card2"))
        # the two collectors
        b.append(plate(t, A, 152, AW, 340))
        b.append(text(t, A + 20, 188, "Monitor", 26, "ink", 170, bold=True, on="plate"))
        b.append(text(t, A + AW - 20, 188, ":8000", 22, "local", 90, bold=True, mono=True, anchor="end", on="plate"))
        for i, (n, every) in enumerate(mods):
            y = 230 + i * 40
            b.append(f'<path d="M{A+20} {y-28}h{AW-40}" stroke="{t["line"]}" stroke-width="1"/>')
            b.append(text(t, A + 20, y, n, 20, "ink", 200, mono=True, on="plate"))
            b.append(text(t, A + AW - 20, y, every, 20, "muted", 72, anchor="end", on="plate"))
        b.append(plate(t, A, 512, AW, 100))
        b.append(text(t, A + 20, 548, "Scanner", 26, "ink", 170, bold=True, on="plate"))
        b.append(text(t, A + AW - 20, 548, ":8001", 22, "local", 90, bold=True, mono=True, anchor="end", on="plate"))
        b.append(text(t, A + 20, 588, "lanscan.py", 20, "ink", 180, mono=True, on="plate"))
        b.append(text(t, A + AW - 20, 588, "10 min", 20, "muted", 90, anchor="end", on="plate"))
        # scrape
        for y in (430, 562):
            b.append(arrow(t, f"M{A+AW+4},{y}H{B-6}", "local"))
            b.append(text(t, (A + AW + B) / 2, y - 12, "/metrics", 20, "ink", 112, mono=True, anchor="middle", on="card2"))
        # browser, pages
        b.append(plate(t, B, 24, BW, 52, rx=26, shadow=False))
        b.append(text(t, B + BW / 2, 58, "Your browser", 22, "ink", 300, bold=True, anchor="middle", on="plate"))
        hw = (BW - 16) / 2
        for x, n, port, l1, l2 in ((B, "Grafana", ":3000", "dashboard,", "no login"), (B + hw + 16, "Flask", ":8080", "home page,", "settings")):
            cx = x + hw / 2
            b.append(arrow(t, f"M{cx-40:g},148V82", "local"))
            b.append(text(t, cx - 26, 124, "HTTP", 20, "ink", 90))
            b.append(plate(t, x, 152, hw, 146))
            b.append(text(t, x + 18, 188, n, 24, "ink", hw - 28, bold=True, on="plate"))
            b.append(text(t, x + 18, 218, port, 20, "local", 90, bold=True, mono=True, on="plate"))
            b.append(text(t, x + 18, 250, l1, 20, "muted", hw - 24, on="plate"))
            b.append(text(t, x + 18, 278, l2, 20, "muted", hw - 24, on="plate"))
            b.append(arrow(t, f"M{cx-40:g},376V304", "local"))
            b.append(text(t, cx - 26, 346, "PromQL", 20, "ink", 104, on="card"))
        b.append(plate(t, B, 380, BW, 232))
        b.append(text(t, B + 20, 420, "Prometheus", 26, "ink", 230, bold=True, on="plate"))
        b.append(text(t, B + BW - 20, 420, ":9090", 22, "local", 90, bold=True, mono=True, anchor="end", on="plate"))
        b.append(text(t, B + 20, 456, "scrapes both every 15 s", 20, "muted", 310, on="plate"))
        b.append(f'<rect x="{B+16}" y="476" width="{BW-32}" height="118" rx="14" fill="{t["local"]}"/>')
        b.append(text(t, B + 34, 508, "rules.yml", 20, "on", 280, bold=True, mono=True, on="local"))
        b.append(text(t, B + 34, 540, "Compares both sides:", 20, "on", 290, on="local"))
        b.append(text(t, B + 34, 570, "your network or ISP?", 20, "on", 290, on="local"))
        b.append(plate(t, A, 630, B + BW - A, 52, rx=14, fill=mix(t["ink"], t["card2"], .07), shadow=False))
        b.append(text(t, A + 20, 663, "Volume /data", 20, "ink", 180, bold=True, on=mix(t["ink"], t["card2"], .07)))
        b.append(text(t, A + 200, 663, "30 days of metrics, outages.jsonl, Grafana state", 20, "muted", 580, on=mix(t["ink"], t["card2"], .07)))
        return "\n".join(b)

    def tall(t, w, h):
        b, L, W = [], 44, 552

        def card(y, h, name, port, lines, x=L, cw=W):
            b.append(plate(t, x, y, cw, h))
            b.append(text(t, x + 20, y + 38, name, 26, "ink", cw - 40 - (90 if port and cw > 400 else 0), bold=True, on="plate"))
            if port and cw > 400:
                b.append(text(t, x + cw - 20, y + 38, port, 22, "local", 90, bold=True, mono=True, anchor="end", on="plate"))
            elif port:
                b.append(text(t, x + 20, y + 68, port, 22, "local", 90, bold=True, mono=True, on="plate"))
            for i, s in enumerate(lines):
                b.append(text(t, x + 20, y + (72 if cw > 400 else 100) + 30 * i, s, 22, "muted", cw - 30, on="plate"))

        def link(y0, y1, label, x=120, on="card"):
            b.append(arrow(t, f"M{x},{y0}V{y1}", "local"))
            b.append(text(t, x + 20, (y0 + y1) / 2 + 8, label, 22, "ink", 460 if x < 200 else 180, on=on))

        card(28, 118, "What it probes", "", ["router, 1.1.1.1, 8.8.8.8, 9.9.9.9,", "three names, two sites, your subnet"])
        b.append(f'<rect x="20" y="206" width="600" height="834" rx="26" fill="none" stroke="{t["local"]}" stroke-width="2" opacity=".55"/>')
        b.append(arrow(t, "M120,252V152", "local"))
        b.append(text(t, 140, 184, "ICMP, DNS, HTTPS, nmap, mDNS", 22, "ink", 480))
        card(256, 122, "Monitor", ":8000", ["ping, DNS, HTTPS every 30 s", "trace 10 min, speed test 3 h"])
        card(404, 88, "Scanner", ":8001", ["devices every 10 min"])
        link(496, 560, "/metrics, every 15 s")
        b.append(plate(t, L, 566, W, 176))
        b.append(text(t, L + 20, 604, "Prometheus", 26, "ink", 300, bold=True, on="plate"))
        b.append(text(t, L + W - 20, 604, ":9090", 22, "local", 90, bold=True, mono=True, anchor="end", on="plate"))
        b.append(f'<rect x="{L+16}" y="624" width="{W-32}" height="102" rx="14" fill="{t["local"]}"/>')
        b.append(text(t, L + 36, 662, "rules.yml", 22, "on", 280, bold=True, mono=True, on="local"))
        b.append(text(t, L + 36, 698, "your network or your ISP?", 24, "on", 470, bold=True, on="local"))
        hw = (W - 20) // 2
        link(746, 804, "PromQL", x=120, on="card2")
        link(746, 804, "PromQL", x=120 + hw + 20, on="card2")
        card(810, 128, "Grafana", ":3000", ["dashboard"], cw=hw)
        card(810, 128, "Flask", ":8080", ["home, settings"], x=L + hw + 20, cw=hw)
        vol = mix(t["ink"], t["card2"], .07)
        b.append(plate(t, L, 958, W, 60, rx=14, fill=vol, shadow=False))
        b.append(text(t, L + 20, 996, "/data", 22, "ink", 90, bold=True, mono=True, on=vol))
        b.append(text(t, L + 116, 996, "30 days, outages.jsonl", 22, "muted", 420, on=vol))
        b.append(text(t, w / 2, 1080, "One container; supervisord runs all five", 22, "muted", 600, anchor="middle", on="card2"))
        return "\n".join(b)

    svg("architecture", title, desc, lambda t, w, h: (wide if w == 1280 else tall)(t, w, h), {"": (1280, 730), "-phone": (640, 1108)})


def rounds(t, x0, x1, y, on):
    """Nine probe rounds: two good, four failed, three good. The code opens on the third failure and dates it back."""
    step = (x1 - x0) / 8
    xs = [x0 + i * step for i in range(9)]
    b = [f'<rect x="{xs[2]-26:g}" y="{y-34}" width="{xs[6]-xs[2]+26:g}" height="68" rx="16" fill="{mix(t["outage"], t[on], .13)}"/>',
         f'<path d="M{x0} {y}H{x1}" stroke="{t["line"]}" stroke-width="3"/>']
    for i, x in enumerate(xs):
        bad = 2 <= i <= 5
        b.append(f'<circle cx="{x:g}" cy="{y}" r="17" fill="{t["outage" if bad else "healthy"]}"/>'
                 + (cross(x, y, t["on"], .95) if bad else check(x - 1, y + 1, t["on"], .95)))
    return "".join(b), xs


def flow():
    title = "Your network or your ISP?"
    desc = ("Each 30 second round is judged in order. Does the router answer? If not, the fault is the local network and the internet is "
            "not judged. Does any internet target answer? If yes, the internet is up. Did the router lose half its pings or more? If yes, "
            "local network; if not, ISP. Three failed rounds in a row open an outage, dated back to the first failed one; the first good round "
            "closes it. If no round finishes for 60 seconds the data is blanked: unknown, never down.")

    def question(t, x, y, w, h, lines, size=22):
        b = [plate(t, x, y, w, h)]
        y0 = y + h / 2 - (len(lines) - 1) * 15 + size * .35
        return "".join(b + [text(t, x + w / 2, y0 + 30 * i, s, size, "ink", w - 16, bold=True, anchor="middle", on="plate") for i, s in enumerate(lines)])

    def wide(t, w, h):
        b = []
        y, qh, my = 40, 116, 98
        b.append(f'<rect x="36" y="{y}" width="218" height="{qh}" rx="58" fill="{t["local"]}"/>')
        b.append(text(t, 145, 92, "One round", 24, "on", 190, bold=True, anchor="middle", on="local"))
        b.append(text(t, 145, 122, "every 30 s", 20, "on", 190, anchor="middle", on="local"))
        qs = [(318, ["Does the router", "answer a ping?"]), (650, ["Does any internet", "target answer?"]), (980, ["Router lost at least", "half its pings?"])]
        qw = 258
        b.append(arrow(t, f"M258,{my}H312"))
        for x, lines in qs:
            b.append(question(t, x, y, qw, qh, lines))
        b.append(arrow(t, f"M{318+qw+4},{my}H644")); b.append(text(t, 610, my - 12, "yes", 20, "ink", 60, anchor="middle"))
        b.append(arrow(t, f"M{650+qw+4},{my}H974")); b.append(text(t, 942, my - 12, "no", 20, "ink", 60, anchor="middle"))
        # exits
        def out(cx, lab, name, colour, *notes):
            b.append(arrow(t, f"M{cx},{y+qh+4}V228"))
            b.append(text(t, cx + 14, 198, lab, 20, "ink", 50))
            b.append(chip(t, cx, 256, name, colour, 22, 48))
            for i, s in enumerate(notes):
                b.append(text(t, cx, 310 + 26 * i, s, 20, "muted", 330, anchor="middle"))
        out(447, "no", "Your network", "local", "internet side on hold:", "it can’t be seen")
        out(779, "yes", "Internet is up", "healthy", "one dead target", "is not an ISP outage")
        out(1048, "yes", "Your network", "local")
        out(1192, "no", "ISP", "isp")
        # debounce
        b.append(plate(t, 36, 376, 1208, 260, rx=24))
        b.append(text(t, 68, 424, "Three failures in a row make an outage", 26, "ink", 640, bold=True, on="plate"))
        r, xs = rounds(t, 100, 760, 512, "plate")
        b.append(r)
        b.append(arrow(t, f"M{xs[2]:g},566V552", "outage")); b.append(text(t, xs[2], 590, "start", 20, "ink", 100, bold=True, anchor="middle", on="plate"))
        b.append(text(t, xs[2], 615, "dated back", 20, "muted", 130, anchor="middle", on="plate"))
        b.append(arrow(t, f"M{xs[4]:g},566V552", "outage")); b.append(text(t, xs[4], 590, "opens", 20, "ink", 100, bold=True, anchor="middle", on="plate"))
        b.append(text(t, xs[4], 615, "3rd failure", 20, "muted", 130, anchor="middle", on="plate"))
        b.append(arrow(t, f"M{xs[6]:g},566V552", "healthy")); b.append(text(t, xs[6], 590, "closes", 20, "ink", 100, bold=True, anchor="middle", on="plate"))
        b.append(text(t, xs[6], 615, "1st reply", 20, "muted", 130, anchor="middle", on="plate"))
        b.append(f'<path d="M832 404V608" stroke="{t["line"]}" stroke-width="1.5"/>')
        b.append(text(t, 868, 424, "And if the monitor stalls?", 24, "ink", 370, bold=True, on="plate"))
        for i, s in enumerate(["No finished round for 60 s:", "the watchdog blanks the data.", "The graphs show “no data”,", "never “down”."]):
            b.append(text(t, 868, 468 + 32 * i, s, 22, "muted", 366, on="plate"))
        return "\n".join(b)

    def tall(t, w, h):
        b = [f'<rect x="36" y="28" width="308" height="80" rx="40" fill="{t["local"]}"/>',
             text(t, 190, 76, "One round, every 30 s", 22, "on", 300, bold=True, anchor="middle", on="local")]
        rows = [(["Does the router", "answer a ping?"], "no", "Your network", "local", "yes"),
                (["Does any internet", "target answer?"], "yes", "Up", "healthy", "no"),
                (["Router lost at least", "half its pings?"], "yes", "Your network", "local", "no")]
        b.append(arrow(t, "M190,112V156"))
        for i, (lines, side, name, colour, on_) in enumerate(rows):
            y = 162 + i * 168
            b.append(question(t, 36, y, 308, 108, lines, 24))
            b.append(arrow(t, f"M348,{y+54}H414")); b.append(text(t, 380, y + 42, side, 22, "ink", 60, anchor="middle"))
            cw = est(name, 22, True) + 30
            b.append(chip(t, 420 + cw / 2, y + 54, name, colour, 22, 48))
            b.append(arrow(t, f"M190,{y+112}V{y+162}")); b.append(text(t, 206, y + 145, on_, 22, "ink", 60))
        b.append(chip(t, 190, 690, "ISP", "isp", 24, 48))
        b.append(plate(t, 24, 744, 592, 268, rx=24))
        b.append(text(t, 50, 788, "Three failures make an outage", 26, "ink", 540, bold=True, on="plate"))
        r, xs = rounds(t, 70, 570, 862, "plate"); b.append(r)
        for i, a, c, col in ((2, "start", "dated back", "outage"), (4, "opens", "3rd failure", "outage"), (6, "closes", "1st reply", "healthy")):
            b.append(arrow(t, f"M{xs[i]:g},920V904", col))
            b.append(text(t, xs[i], 948, a, 22, "ink", 100, bold=True, anchor="middle", on="plate"))
            b.append(text(t, xs[i], 978, c, 21, "muted", 124, anchor="middle", on="plate"))
        b.append(text(t, 320, 1056, "No finished round for 60 s?", 22, "ink", 580, bold=True, anchor="middle", on="card2"))
        b.append(text(t, 320, 1088, "Shown as “no data”, never “down”.", 22, "muted", 580, anchor="middle", on="card2"))
        return "\n".join(b)

    svg("decision", title, desc, lambda t, w, h: (wide if w == 1280 else tall)(t, w, h), {"": (1280, 672), "-phone": (640, 1122)})


# --------------------------------------------------------------------------- event log
def event_log():
    """The closed outages in event-log.jsonl, which the app's own OutageLog wrote from the sample week."""
    rows = [json.loads(line) for line in (HERE / "event-log.jsonl").read_text().splitlines()]
    longest = max(r["duration_seconds"] for r in rows)
    said = "; ".join(f'{r["start_iso"][:10]} {r["start_iso"][11:16]}, {"ISP" if r["scope"] == "internet" else "your network"}, '
                     f'{r["duration_seconds"] / 60:g} minutes' for r in rows)

    def draw(t, w, h):
        wide = w == 1280
        x0, x1 = (32, 1248) if wide else (20, 620)
        size = 24 if wide else 22
        cols = (x0 + 32, x0 + 330, x0 + 560, x1 - 32) if wide else (x0 + 22, x0 + 210, x0 + 344, x1 - 22)
        b = [plate(t, x0, 28, x1 - x0, h - 60, rx=24)]
        b.append(text(t, cols[0], 76, "outages.jsonl", 26, "ink", 300, bold=True, mono=True, on="plate"))
        b.append(text(t, cols[3], 76, "sample data", 22, "muted", 200, bold=True, anchor="end", on="plate"))
        top, step = 104, 64
        for i, r in enumerate(rows):
            y = top + i * step
            b.append(f'<path d="M{cols[0]} {y}H{cols[3]}" stroke="{t["line"]}" stroke-width="1.5"/>')
            when = datetime.fromtimestamp(r["start"], tz=timezone.utc)
            b.append(text(t, cols[0], y + 41, f"{when:%d %b}, {when:%H:%M}" if wide else f"{when:%d %b}", size, "ink", cols[1] - cols[0] - 10, on="plate"))
            isp = r["scope"] == "internet"
            name, colour = ("ISP" if isp else "Your network" if wide else "You"), "isp" if isp else "local"
            b.append(chip(t, cols[1] + (est(name, 22, True) + 30) / 2, y + 32, name, colour, 22, 38))
            room = cols[3] - cols[2] - (120 if wide else 96)
            b.append(f'<rect x="{cols[2]}" y="{y+23}" width="{room*r["duration_seconds"]/longest:.1f}" height="18" rx="9" fill="{t[colour]}"/>')
            b.append(text(t, cols[3], y + 41, f'{r["duration_seconds"] / 60:g} min', size, "ink", 110, bold=True, anchor="end", on="plate"))
        return "\n".join(b)

    height = 104 + 64 * len(rows) + 44
    svg("event-log", "The outage log", f"Closed outages in the sample week, with the side each one was pinned to. {said}.",
        draw, {"": (1280, height), "-phone": (640, height)})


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
    project_icon(); hero(); architecture(); flow(); event_log()
    write_tokens()
    print(f"{len(list(OUT.glob('*.svg')))} SVGs, min text contrast "
          f"{min(TEXT_PAIRS.values())}:1 -> {OUT}")
