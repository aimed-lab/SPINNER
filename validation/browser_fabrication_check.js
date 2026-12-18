// Check that the explorer never shows fabricated scores when /api/analyze fails.
// Usage: NODE_PATH=$(npm root -g) node validation/browser_fabrication_check.js <web_dir>
// (Playwright + Chromium required). Simulates 429, 400 and an unreachable backend.
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const dir = process.argv[2];
(async () => {
  const browser = await chromium.launch();
  for (const status of [429, 400, 'network-down']) {
    const page = await browser.newPage();
    await page.route('**/*', async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname === '/api/analyze') {
        if (status === 'network-down') return route.abort('connectionrefused');
        return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify({ error: `HTTP ${status} from backend` }) });
      }
      const f = url.pathname === '/' ? 'index.html' : path.basename(url.pathname);
      const p = path.join(dir, f);
      if (!fs.existsSync(p)) return route.fulfill({ status: 404, body: '' });
      const type = f.endsWith('.js') ? 'text/javascript' : f.endsWith('.css') ? 'text/css' : 'text/html';
      return route.fulfill({ status: 200, contentType: type, body: fs.readFileSync(p) });
    });
    await page.goto('http://spinner.test/');
    const r = await page.evaluate(async () => {
      let res; try { res = await fetch('/api/analyze', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: 'A\tB\t0.9\nB\tC\t0.8\nC\tD\t0.7', iterations: 80 }) }); } catch (e) { return { fetchRejected: String(e) }; }
      let body = null; try { body = await res.json(); } catch (e) {}
      return { status: res.status, ok: res.ok, error: body && body.error,
        edges: body && body.edges ? body.edges.length : null,
        firstEdgeWiper2: body && body.edges && body.edges[0] ? body.edges[0].wiper2 : null,
        nodes: body && body.nodes ? body.nodes.length : null };
    });
    await page.waitForTimeout(1500);
    const summary = await page.evaluate(() => { const el = document.getElementById('summary'); return el ? el.textContent.trim().slice(0, 140) : null; });
    console.log(`backend=${status}:`, JSON.stringify(r), '| UI summary:', JSON.stringify(summary));
    await page.close();
  }
  await browser.close();
})();
