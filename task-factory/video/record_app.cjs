const { chromium } = require('playwright-core');
const fs = require('fs');
const OUT = process.argv[2];
const BASE = 'http://localhost:5173';
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
(async () => {
  const b = await chromium.launch({ channel: 'chrome' });
  const ctx = await b.newContext({ viewport: { width: 1600, height: 900 }, recordVideo: { dir: OUT, size: { width: 1600, height: 900 } } });
  await ctx.addInitScript(() => {
    window.addEventListener('DOMContentLoaded', () => {
      const c = document.createElement('div');
      c.style.cssText = 'position:fixed;z-index:2147483647;width:22px;height:22px;border-radius:50%;background:rgba(14,165,233,.55);border:2px solid #fff;pointer-events:none;left:-50px;top:-50px;transform:translate(-50%,-50%);transition:transform .1s';
      document.body.appendChild(c);
      addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; });
      addEventListener('mousedown', () => c.style.transform = 'translate(-50%,-50%) scale(.6)');
      addEventListener('mouseup', () => c.style.transform = 'translate(-50%,-50%) scale(1)');
    });
  });
  const page = await ctx.newPage();
  const log = (m) => console.log(m);
  const moveTo = async (loc) => {
    const bx = await loc.boundingBox(); if (!bx) return;
    await page.mouse.move(bx.x + bx.width / 2, bx.y + bx.height / 2, { steps: 25 });
  };
  const click = async (loc) => { await moveTo(loc); await sleep(350); await loc.click(); };
  const scroll = async (total, step = 60, pause = 45) => {
    for (let y = 0; y < total; y += step) { await page.mouse.wheel(0, step); await sleep(pause); }
  };
  const go = async (path, hold = 1800) => { await page.goto(BASE + path); await page.waitForLoadState('networkidle').catch(()=>{}); await sleep(hold); };
  const nav = async (name) => {
    const l = page.locator('nav.nav a', { hasText: name }).first();
    if (await l.count()) { await click(l); await page.waitForLoadState('networkidle').catch(()=>{}); await sleep(1500); return true; }
    log('no nav ' + name); return false;
  };
  const step = async (name, fn) => { try { await fn(); log('ok ' + name); } catch (e) { log('FAIL ' + name + ' ' + e.message.split('\n')[0]); } };

  await step('login', async () => {
    await go('/login', 2500);
    const btns = page.locator('.demo-acct');
    log('accounts ' + await btns.count());
    await moveTo(btns.first()); await sleep(1200);
    // hover through each account
    for (let i = 1; i < Math.min(4, await btns.count()); i++) { await moveTo(btns.nth(i)); await sleep(500); }
  });
  await step('signin-admin', async () => {
    const admin = page.locator('.demo-acct', { hasText: /admin/i }).first();
    await click(admin);
    await page.waitForURL(u => !u.pathname.includes('login'), { timeout: 15000 });
    await sleep(2500);
  });
  const links = await page.locator('nav.nav a').allTextContents();
  log('NAV: ' + JSON.stringify(links));
  for (const name of links) {
    await step('page ' + name, async () => {
      await nav(name.trim());
      await scroll(900);
      await sleep(900);
      await page.mouse.wheel(0, -2000); await sleep(800);
    });
    if (/disruption/i.test(name)) {
      await step('open-event', async () => {
        const row = page.locator('a[href^="/disruptions/"]').first();
        await click(row); await page.waitForLoadState('networkidle').catch(()=>{}); await sleep(2000);
        await scroll(1800); await sleep(1000); await page.mouse.wheel(0, -4000); await sleep(800);
      });
    }
    if (/approval/i.test(name)) {
      await step('open-approval', async () => {
        const row = page.locator('a[href^="/approvals/"]').first();
        await click(row); await page.waitForLoadState('networkidle').catch(()=>{}); await sleep(2000);
        await scroll(1800); await sleep(1000); await page.mouse.wheel(0, -4000); await sleep(800);
      });
    }
  }
  await sleep(1500);
  await ctx.close(); await b.close();
})();
