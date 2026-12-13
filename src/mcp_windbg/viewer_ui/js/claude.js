// ---- An assistant driving the page (MCP tools viewer_show, viewer_note, run_*_command) ----
let unseen = 0, seq = 0, generation = null;
const EV = { dump: "read from the dump", code: "read from the code", inferred: "inferred" };
function noteHtml(n) {
  const go = [];
  if (n.thread != null) go.push(`<a data-go="thread" data-thread="${esc(n.thread)}" data-frame="${n.frame ?? ""}">thread ${esc(n.thread)}${n.frame != null ? ", frame " + esc(n.frame) : ""}</a>`);
  if (n.address) go.push(`<a data-go="memory" data-address="${esc(n.address)}">memory ${esc(n.address)}</a>`);
  if (n.report) go.push(`<a data-go="report" data-report="${esc(n.report)}">report: ${esc(n.report)}</a>`);
  return `<div class="note" id="note-${n.id}"><div class="h">${n.id}. ${esc(n.title)}<span class="ev ${esc(n.evidence)}">${esc(EV[n.evidence] || n.evidence)}</span></div>
    <div>${linkify(n.text || "")}</div>${n.source ? `<div class="muted mono" style="font-size:12px">${esc(n.source)}</div>` : ""}${go.length ? `<div class="go">Show: ${go.join("")}</div>` : ""}</div>`;
}
document.addEventListener("click", e => {
  const a = e.target.closest && e.target.closest("[data-go]");
  if (!a) return;
  if (a.dataset.go === "thread") openThread(a.dataset.thread, null, a.dataset.frame === "" ? null : a.dataset.frame);
  if (a.dataset.go === "memory") showMemory(a.dataset.address);
  if (a.dataset.go === "report") openReport(a.dataset.report);
});
function bump() {
  if (isShown("claude")) return;
  unseen++;
  const b = $("claude-badge"); if (b) { b.textContent = unseen; b.hidden = false; }
  $("st-claude").textContent = `Claude: ${unseen} new`;
}
function handle(e) {
  if (e.type === "note") {
    if ($("claude-notes").querySelector(":scope > .muted")) $("claude-notes").innerHTML = "";
    $("claude-notes").insertAdjacentHTML("beforeend", noteHtml(e.note)); bump();
    toast(`Claude: ${e.note.title}`);
  } else if (e.type === "command") {
    if ($("claude-log").querySelector(":scope > .muted")) $("claude-log").innerHTML = "";
    $("claude-log").insertAdjacentHTML("afterbegin", `<details class="logrow"><summary>${esc(new Date(e.time * 1000).toLocaleTimeString())}  ${esc(e.command)}</summary><pre class="mono">${linkify(e.output || "")}</pre></details>`);
    const out = $("console-out");
    out.insertAdjacentHTML("beforeend", `<span class="cmd">Claude&gt; ${esc(e.command)}</span>\n${linkify(e.output || "")}\n`);
    out.scrollTop = out.scrollHeight; bump();
  } else if (e.type === "show") {
    if (e.message) toast(`Claude: ${e.message}`);
    if (e.view === "thread") openThread(e.thread, e.function || null, e.frame);
    else if (e.view === "memory") showMemory(e.address, false, e.length);
    else if (e.view === "report") openReport(e.report);
    else if (e.view === "note") { activate("claude"); const el = $("note-" + e.note); if (el) el.scrollIntoView({ block: "center" }); }
    else if (e.view === "overview") activate("map");
    else if (e.view === "console") activate("command");
    else if (e.view && PANES[e.view]) activate(e.view);
  }
}
async function poll() {
  for (;;) {
    try {
      const r = await api(`/api/events?since=${seq}&wait=20`);
      // Another tab opened or closed a dump: this page shows the old one.
      if (generation !== null && r.generation !== undefined && r.generation !== generation) { location.reload(); return; }
      for (const e of r.events) handle(e);
      seq = r.seq;
    } catch (e) { await new Promise(r => setTimeout(r, 3000)); }
  }
}
