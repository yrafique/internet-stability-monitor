"""Takes the README screenshots from the sample container (run_sample.sh) and frames them.

Usage, from the repo root: python3 docs/assets/shoot.py [output dir, default docs/screenshots] [name ...]
Needs playwright (with chromium) and Pillow. Run it while the last sample outage is open: run_sample.sh prints
when it starts, and it lasts 26 minutes. Pages are captured at 2x, UTC, once per theme; nothing on them is edited.
The bar above each window is added here and says that the data is made up.
"""
import base64
import io
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/screenshots")
ONLY = set(sys.argv[2:])
DASH = "http://127.0.0.1:13000/d/internet-stability-monitor?orgId=1&kiosk&timezone=utc&theme={mode}&from={frm}&to=now"
HOME = "http://127.0.0.1:18080"
# name: (range, first and last panel title of the crop)
CROPS = {
    "overview": ("now-12h", "Connection Status", "Latency — local network vs ISP / internet"),
    "latency": ("now-24h", "Latency per Target (avg RTT)", "HTTP Response Time"),
    "outages": ("now-36h", "Outage Timeline (local network vs ISP / internet)", "Outage Summary per Scope"),
    "speed": ("now-6d", "Bufferbloat Grade", "Latest Speed"),
    "devices": ("now-1h", "Responding now", "Devices on the local network"),
}
FRAME = {"light": dict(bar="#eef1f5", ink="#55606d", edge="rgba(20,30,45,.16)", bezel="#1b1f26"),
         "dark": dict(bar="#1d232d", ink="#a5b0bd", edge="rgba(255,255,255,.16)", bezel="#2b323d")}
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"


def uri(png):
    return "data:image/png;base64," + base64.b64encode(png).decode()


def window(png, label, mode, width):
    f = FRAME[mode]
    return (f'<div style="width:{width}px;border-radius:14px;overflow:hidden;box-shadow:0 0 0 1px {f["edge"]},0 3px 8px rgba(0,0,0,.12),'
            f'0 18px 40px rgba(0,0,0,.24)"><div style="height:44px;background:{f["bar"]};color:{f["ink"]};font:600 18px/44px {FONT};'
            f'text-align:center">{label} · sample data</div><img src="{uri(png)}" style="display:block;width:100%"></div>')


def phone(png, mode, width):
    f = FRAME[mode]
    return (f'<div style="width:{width}px;padding:10px;background:{f["bezel"]};border-radius:46px;box-shadow:0 0 0 1px {f["edge"]},'
            f'0 22px 48px rgba(0,0,0,.38)"><img src="{uri(png)}" style="display:block;width:100%;border-radius:36px"></div>')


def save(browser, html, path, pad="24px 32px 52px"):
    page = browser.new_page(viewport={"width": 1600, "height": 1200}, device_scale_factor=2)
    page.set_content(f'<body style="margin:0;background:transparent"><div id="f" style="display:inline-block;padding:{pad}">{html}</div>')
    page.wait_for_timeout(200)
    raw = page.locator("#f").screenshot(omit_background=True)
    page.close()
    im = Image.open(io.BytesIO(raw)).convert("RGBA")
    im.save(path, lossless=True, method=6)  # carries no metadata
    size = path.stat().st_size
    assert size < 500_000, f"{path}: {size} bytes"
    print(f"{path} {im.width}x{im.height} {size // 1024} KB")


def crop_dashboard(browser, name, mode):
    frm, first, last = CROPS[name]
    page = browser.new_page(viewport={"width": 1240, "height": 5200}, device_scale_factor=2, color_scheme=mode, timezone_id="UTC")
    page.goto(DASH.format(mode=mode, frm=frm), wait_until="networkidle")
    page.get_by_text("Advanced Analytics & Outages", exact=True).wait_for()
    page.wait_for_timeout(5000)
    boxes = [page.locator(f'section[data-testid="data-testid Panel header {t}"]').bounding_box() for t in (first, last)]
    y0, y1 = boxes[0]["y"] - 8, boxes[1]["y"] + boxes[1]["height"] + (-70 if name == "outages" else 8)  # the table ends in empty space
    png = page.screenshot(clip={"x": 0, "y": y0, "width": 1240, "height": y1 - y0})
    page.close()
    return png


def labelled(html, mode):
    """A phone has no title bar, so the sample-data note goes under it."""
    return html + f'<div style="font:600 20px/52px {FONT};text-align:center;color:{FRAME[mode]["ink"]}">sample data</div>'


def web(browser, path, mode, width, height):
    page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=2 if width > 600 else 3,
                            color_scheme=mode, timezone_id="UTC", locale="en-GB")
    page.goto(path if "://" in path else HOME + path, wait_until="networkidle")
    page.wait_for_timeout(5000 if "://" in path else 1000)
    png = page.screenshot()
    page.close()
    return png


with sync_playwright() as p:
    b = p.chromium.launch()
    OUT.mkdir(parents=True, exist_ok=True)
    for mode in ("light", "dark"):
        for name in CROPS:
            if not ONLY or name in ONLY:
                save(b, window(crop_dashboard(b, name, mode), "localhost:3000", mode, 1240), OUT / f"{name}-{mode}.webp")
        if not ONLY or "home" in ONLY:
            save(b, f'<div style="position:relative;width:1220px;height:740px"><div>{window(web(b, "/", mode, 1000, 596), "localhost:8080", mode, 1000)}</div>'
                    f'<div style="position:absolute;right:0;top:70px">{phone(web(b, "/", mode, 390, 812), mode, 300)}</div></div>', OUT / f"home-{mode}.webp")
            save(b, labelled(phone(web(b, "/", mode, 390, 812), mode, 390), mode), OUT / f"home-phone-{mode}.webp", "24px 32px 8px")
        if not ONLY or "overview-phone" in ONLY:
            save(b, labelled(phone(web(b, DASH.format(mode=mode, frm="now-12h"), mode, 390, 702), mode, 390), mode),
                 OUT / f"overview-phone-{mode}.webp", "24px 32px 8px")
        if not ONLY or "settings" in ONLY:
            save(b, window(web(b, "/settings", mode, 1100, 760), "localhost:8080/settings", mode, 1100), OUT / f"settings-{mode}.webp")
    b.close()
