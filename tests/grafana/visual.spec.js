// Opens every panel of every dashboard (viewPanel works for collapsed rows too), screenshots it
// and fails on "No data", error messages or the red error corner. Results -> out/visual_results.json
const { test, expect } = require('@playwright/test');
const fs = require('fs'), path = require('path');

const OUT = path.join(__dirname, 'out');
const slug = s => String(s).replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '').toLowerCase();

function allowlist() { // same tiny format as api_test.py (no YAML dependency)
  const out = []; let cur;
  const f = path.join(__dirname, 'expected_empty.yml');
  if (!fs.existsSync(f)) return out;
  for (const line of fs.readFileSync(f, 'utf8').split('\n')) {
    if (/^\s*#/.test(line)) continue;
    const m = line.split(' #')[0].match(/^\s*(- )?(dashboard|panel|reason):\s*(.*?)\s*$/);
    if (!m) continue;
    if (m[1]) out.push(cur = {});
    if (cur) cur[m[2]] = m[3].replace(/^["']|["']$/g, '');
  }
  return out;
}
const flatten = ps => ps.flatMap(p => [p, ...flatten(p.panels || [])]);

test('every panel renders data without errors', async ({ page, request }) => {
  const allow = allowlist();
  const rows = [];
  const dashes = await (await request.get('/api/search?type=dash-db&limit=5000')).json();
  expect(dashes.length, 'no dashboards found').toBeGreaterThan(0);
  for (const d of dashes) {
    const dash = (await (await request.get('/api/dashboards/uid/' + d.uid)).json()).dashboard;
    fs.mkdirSync(path.join(OUT, d.uid), { recursive: true });
    for (const p of flatten(dash.panels || [])) {
      if (['row', 'text'].includes(p.type)) continue;
      const title = p.title || `panel ${p.id}`;
      await page.goto(`/d/${d.uid}?viewPanel=${p.id}&kiosk&from=now-1h&to=now`);
      const content = page.locator('[data-testid="data-testid panel content"], [data-testid="panel content"]').first();
      let reason = '';
      try { await content.waitFor({ timeout: 20000 }); } catch (e) { reason = 'panel did not render'; }
      await page.locator('[aria-label="Panel loading bar"]').waitFor({ state: 'detached', timeout: 20000 }).catch(() => {});
      await page.waitForTimeout(1500);
      await page.screenshot({ path: path.join(OUT, d.uid, `${p.id}-${slug(title)}.png`) });
      if (!reason) {
        const errs = await page.locator('[data-testid*="Panel data error message"], [data-testid*="Panel status"]').allTextContents();
        const err = await page.locator('[data-testid*="Panel data error message"], [data-testid*="Panel status"]').count();
        const text = (await content.innerText().catch(() => '')).trim();
        if (err) reason = 'error indicator: ' + (errs.join(' ').trim() || 'red corner');
        else if (/\bno data\b/i.test(text)) reason = 'No data';
        else if (p.fieldConfig?.defaults?.noValue && isNaN(p.fieldConfig.defaults.noValue) && text.includes(p.fieldConfig.defaults.noValue)) reason = 'noValue shown: ' + p.fieldConfig.defaults.noValue;
        else if (/\berror\b/i.test(text)) reason = 'Error text: ' + text.slice(0, 80);
      }
      const a = allow.find(x => (!x.dashboard || x.dashboard === d.uid) && [title, String(p.id)].includes(x.panel));
      const status = !reason ? 'PASS' : a ? 'SKIP' : 'FAIL';
      rows.push([dash.title, title, status, status === 'SKIP' ? a.reason : reason]);
      expect.soft(status, `${dash.title} / ${title}: ${reason}`).not.toBe('FAIL');
    }
  }
  fs.writeFileSync(path.join(OUT, 'visual_results.json'), JSON.stringify(rows, null, 1));
});
