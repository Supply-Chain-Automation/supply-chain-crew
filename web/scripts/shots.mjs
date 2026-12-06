// Screenshot helper: node scripts/shots.mjs  (needs dev server on :5173 in mock mode and Chrome installed)
import { chromium } from 'playwright-core';
const out = process.env.OUT || 'shots';
const b = await chromium.launch({ channel: 'chrome' });
async function session(role, vp, shots) {
  const ctx = await b.newContext({ viewport: vp, deviceScaleFactor: 1 });
  const p = await ctx.newPage();
  const errs = []; p.on('pageerror', (e) => errs.push(e.message)); p.on('console', (m) => m.type() === 'error' && errs.push(m.text()));
  await p.goto('http://localhost:5173/login');
  await p.fill('#em', `${role}@aravalli.local`); await p.fill('#pw', 'demo'); await p.click('button.btn.primary');
  await p.waitForTimeout(800);
  for (const [name, url, act] of shots) {
    await p.goto('http://localhost:5173' + url); await p.waitForTimeout(900);
    if (act) await act(p);
    await p.screenshot({ path: `${out}/${name}.png`, fullPage: true });
    const sw = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    console.log(name, 'hscroll', sw);
  }
  console.log(role, 'errors', errs);
  await ctx.close();
}
await session('analyst', { width: 1280, height: 900 }, [
  ['overview', '/overview'], ['event', '/disruptions/DD-0412', async (p) => { await p.click('#tab-parts'); await p.click('.xp button'); }],
  ['run', '/runs', async (p) => { await p.click('text=Simulate a search failure'); await p.click('text=Start run'); await p.waitForTimeout(5000); }],
  ['disruptions', '/disruptions'],
]);
await session('cfo', { width: 390, height: 844 }, [['approval-phone', '/approvals/DD-0412'], ['overview-phone', '/overview'], ['event-phone', '/disruptions/DD-0412'], ['run-phone', '/runs']].filter(Boolean));
await session('ops_manager', { width: 390, height: 844 }, [['approval-locked-phone', '/approvals/DD-0412']]);
await b.close();
