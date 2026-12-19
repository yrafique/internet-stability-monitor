// Frames a raw screenshot for the README: rounded corners, hairline edge, soft shadow, transparent margin.
// Output is a 2x PNG that reads on GitHub's light (#ffffff) and dark (#0d1117) pages.
//
// Usage, from the repo root (Playwright comes from the Grafana panel tests):
//   (cd tests/grafana && npm ci && npx playwright install chromium)
//   NODE_PATH=tests/grafana/node_modules node docs/assets/frame.js <raw.png> <out.png> [inputScale=2]
//   inputScale: device scale the raw shot was captured at (2 for a 2x capture), so it is not upscaled.
const { chromium } = require('playwright');
const fs = require('fs');

const [src, out, scaleArg] = process.argv.slice(2);
if (!src || !out) { console.error('usage: node frame.js <raw.png> <out.png> [inputScale=2]'); process.exit(2); }
const inputScale = Number(scaleArg || 2);
const png = fs.readFileSync(src);
if (png.readUInt32BE(0) !== 0x89504e47) { console.error(`${src}: not a PNG`); process.exit(2); }
const w = png.readUInt32BE(16) / inputScale, h = png.readUInt32BE(20) / inputScale;  // IHDR width/height in CSS px

const MARGIN = 28, RADIUS = 12;
const html = `<!doctype html><html><body style="margin:0;background:transparent">
<div id="f" style="padding:${MARGIN}px ${MARGIN}px ${MARGIN + 8}px;display:inline-block">
  <img src="data:image/png;base64,${png.toString('base64')}" width="${w}" height="${h}" style="display:block;
    border-radius:${RADIUS}px;
    box-shadow:0 0 0 1px rgba(127,127,127,.28), 0 2px 6px rgba(0,0,0,.16), 0 12px 28px rgba(0,0,0,.22)">
</div></body></html>`;

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: Math.ceil(w + 2 * MARGIN), height: Math.ceil(h + 2 * MARGIN + 8) },
    deviceScaleFactor: 2 });
  await page.setContent(html);
  await page.locator('#f').screenshot({ path: out, omitBackground: true });
  await browser.close();
  console.log(`${out}: ${Math.round((w + 2 * MARGIN) * 2)} px wide, framed from ${src}`);
})();
