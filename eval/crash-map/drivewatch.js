// Watch the viewer while drive_check.py drives it through the MCP server; screenshot it,
// then print what the page showed as one JSON line.
//   node eval/crash-map/drivewatch.js <url> <prefix>
const { chromium } = require('playwright');
(async () => {
  const [url, prefix] = process.argv.slice(2);
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  p.on('response', r => { if (r.status() >= 500) errs.push(`${r.status()} ${r.url().replace(/t=[^&]+/, 't=*')}`); });
  await p.goto(url);
  await p.waitForTimeout(16000);
  await p.screenshot({ path: prefix + '-1-thread.png' });
  await p.waitForTimeout(22000);
  await p.screenshot({ path: prefix + '-2-report.png' });
  await p.click('nav button[data-v=claude]'); await p.waitForTimeout(800);
  await p.screenshot({ path: prefix + '-3-claude.png' });
  const notes = await p.locator('#claude-notes .note').count();
  const commands = await p.locator('#claude-log .logrow').count();
  console.log(JSON.stringify({ notes, commands, errors: errs }));
  await b.close();
})();
