const { defineConfig, chromium } = require('@playwright/test');
const fs = require('fs'), os = require('os'), path = require('path');

// If the browser build matching this Playwright version is not installed, fall back to any cached chromium.
function fallbackChromium() {
  if (process.env.PW_CHROMIUM) return process.env.PW_CHROMIUM;
  try { if (fs.existsSync(chromium.executablePath())) return undefined; } catch (e) {}
  const roots = [process.env.PLAYWRIGHT_BROWSERS_PATH, path.join(os.homedir(), 'Library/Caches/ms-playwright'),
    path.join(os.homedir(), '.cache/ms-playwright'), path.join(process.env.LOCALAPPDATA || '', 'ms-playwright')].filter(Boolean);
  const names = ['chrome-headless-shell', 'chrome-headless-shell.exe', 'chrome', 'chrome.exe', 'Google Chrome for Testing'];
  const walk = (d, depth) => {
    if (depth > 5) return;
    let ents = []; try { ents = fs.readdirSync(d, { withFileTypes: true }); } catch (e) { return; }
    for (const e of ents.sort((a, b) => b.name.localeCompare(a.name, undefined, { numeric: true }))) {
      const p = path.join(d, e.name);
      if (e.isFile() && names.includes(e.name)) return p;
      if (e.isDirectory() && !e.name.endsWith('.app') && !/^(ffmpeg|webkit|firefox)/.test(e.name)) { const r = walk(p, depth + 1); if (r) return r; }
    }
  };
  for (const r of roots) {
    for (const prefix of ['chromium_headless_shell', 'chromium']) {
      const dirs = fs.existsSync(r) ? fs.readdirSync(r).filter(n => n.startsWith(prefix + '-')).sort((a, b) => b.localeCompare(a, undefined, { numeric: true })) : [];
      for (const d of dirs) { const f = walk(path.join(r, d), 0); if (f) return f; }
    }
  }
}

module.exports = defineConfig({
  testDir: '.',
  testMatch: 'visual.spec.js',
  outputDir: 'out/pw-artifacts',
  timeout: 1800000,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: process.env.GRAFANA_URL || 'http://localhost:3000',
    viewport: { width: 1400, height: 800 },
    launchOptions: { executablePath: fallbackChromium() },
  },
});
