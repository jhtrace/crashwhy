// ---- Reports ----
let REPORTS = [], reportsPromise = null, reportOpen = null;
const reportCache = {};
function loadReports() { return reportsPromise = reportsPromise || readReports(); }
async function readReports() {
  try { REPORTS = await api("/api/reports"); } catch (e) { $("report-list").innerHTML = `<div class="item err">${esc(e.message)}</div>`; return; }
  $("report-list").innerHTML = REPORTS.map(r => `<div class="item" data-id="${esc(r.id)}"><div class="t">${esc(r.title)}</div><div class="s">${esc(r.about)}</div></div>`).join("");
  for (const el of $("report-list").children) el.onclick = () => openReport(el.dataset.id);
  if (RIBBON === "analysis") renderRibbon();
}
async function openReport(id) {
  await loadReports();
  const r = REPORTS.find(x => x.id === id);
  if (!r) { toast(`No report "${id}" for this dump`); return; }
  reportOpen = id;
  activate("reports");
  report({ view: "reports", report: id });
  for (const el of $("report-list").children) el.classList.toggle("on", el.dataset.id === id);
  $("report-pane").innerHTML = `<b>${esc(r.title)}</b><div class="muted" style="font-size:12px;margin-bottom:6px">${esc(r.about)}</div><pre class="mono" id="report-out">Running... (the debugger's analysis can take a minute)</pre>`;
  try {
    reportCache[id] = reportCache[id] || (await api(`/api/report?id=${encodeURIComponent(id)}`)).output;
    if (reportOpen === id) $("report-out").innerHTML = linkify(reportCache[id]);
  } catch (e) { if (reportOpen === id) $("report-out").innerHTML = `<span class="err">${esc(e.message)}</span>`; }
}
