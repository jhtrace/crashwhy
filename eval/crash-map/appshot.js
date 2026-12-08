// Screenshots of the dump viewer: overview, a thread, memory, modules, console.
//   node eval/crash-map/appshot.js <url> <prefix> <address> <console command>
const { chromium } = require('playwright');
(async () => {
  const [url, prefix] = process.argv.slice(2);
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message)); p.on('console', m => m.type() === 'error' && errs.push(m.text()));
  await p.goto(url); await p.waitForTimeout(2500);
  await p.screenshot({ path: prefix + '-1-overview.png' });
  // A frame in the map -> open the thread
  const f = p.frameLocator('#map');
  await p.click('nav button[data-v=threads]'); await p.waitForTimeout(2500);
  await p.click('#thread-list .item >> nth=0'); await p.waitForTimeout(3500);
  await p.screenshot({ path: prefix + '-2-thread.png' });
  await p.waitForTimeout(3000);
  await p.evaluate(() => { const d = document.querySelector('#frame-detail'); if (d) d.scrollIntoView(); });
  await p.screenshot({ path: prefix + '-2b-frame.png' });
  await p.click('nav button[data-v=memory]'); await p.fill('#mem-addr', process.argv[4] || '0x0'); await p.click('#mem-go'); await p.waitForTimeout(2500);
  await p.screenshot({ path: prefix + '-3-memory.png' });
  await p.click('nav button[data-v=modules]'); await p.waitForTimeout(2000);
  await p.screenshot({ path: prefix + '-4-modules.png' });
  await p.click('nav button[data-v=reports]');
  await p.waitForFunction(() => { const o = document.querySelector('#report-out'); return o && !/^Running/.test(o.textContent); }, null, { timeout: 600000 }).catch(() => {});
  await p.screenshot({ path: prefix + '-6-reports.png' });
  await p.click('nav button[data-v=console]');
  for (const c of [process.argv[5] || 'info threads', 'k', 'r', 'u']) { await p.fill('#console-in', c); await p.press('#console-in', 'Enter'); await p.waitForTimeout(2500); }
  await p.screenshot({ path: prefix + '-5-console.png' });
  console.log(errs.join('\n') || 'no errors');
  await b.close();
})();
