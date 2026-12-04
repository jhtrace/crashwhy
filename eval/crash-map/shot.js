// Screenshot every crash map in a folder: the top of the page, and the page after two steps.
//   node eval/crash-map/shot.js <dir>
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
(async () => {
  const dir = process.argv[2];
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
  const errors = {};
  p.on('pageerror', e => (errors[p.url()] = (errors[p.url()] || []).concat(e.message)));
  for (const f of fs.readdirSync(dir).filter(f => f.endsWith('.html'))) {
    await p.goto('file://' + path.resolve(dir, f));
    await p.waitForTimeout(1500);
    await p.screenshot({ path: path.join(dir, f.replace('.html', '.png')), fullPage: true });
  }
  fs.writeFileSync(path.join(dir, 'page-errors.json'), JSON.stringify(errors, null, 1));
  console.log(JSON.stringify(errors));
  await b.close();
})();
