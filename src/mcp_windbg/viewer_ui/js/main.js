// ---- Start ----
(async function start() {
  try { PREFS = await api("/api/prefs"); } catch (e) { PREFS = {}; }
  if (validLayout(PREFS.layout)) LAYOUT = normalize(PREFS.layout) || defaultLayout();
  applyTheme();
  $("script").value = typeof PREFS.script === "string" ? PREFS.script : "";
  tidy(); render();
  prefsReady = true;
  try { INFO = await api("/api/info"); } catch (e) { INFO = { open: false, can_open: true }; toast(e.message); }
  generation = INFO.generation ?? null;
  $("open-native").hidden = !INFO.native_picker;
  $("bs-close").disabled = !INFO.open || !INFO.can_open;
  for (const b of document.querySelectorAll("#backstage [data-bs=open], #backstage [data-bs=recent]")) b.disabled = !INFO.can_open;
  renderRibbon();
  if (!INFO.open) {
    $("titlebar").querySelector(".dump").textContent = "No dump open";
    $("console-out").innerHTML = `<span class="ran">Open a dump (File &gt; Open, or Ctrl+O) to start.</span>`;
    openBackstage("open");
    poll();
    return;
  }
  const name = INFO.dump.split(/[\\/]/).pop();
  $("dump").textContent = INFO.dump;
  $("kindlabel").textContent = `${INFO.platform} · ${INFO.console}`;
  $("st-dump").textContent = INFO.dump;
  document.title = "crashwhy: " + name;
  $("prompt").textContent = `${INFO.kind}>`;
  $("console-in").placeholder = `${INFO.console} or WinDbg command`;
  $("console-out").insertAdjacentHTML("afterbegin", `<span class="ran">${esc(INFO.console_help || "")}</span>\n\n`);
  $("map").src = "/map?t=" + TOKEN;
  if (!INFO.can_open) $("st-dump").textContent += "  (opened by the assistant)";
  api("/api/usernotes").then(n => { $("user-notes").value = n.text || ""; }).catch(() => {});
  api("/api/notes").then(ns => { if (ns.length) $("claude-notes").innerHTML = ns.map(noteHtml).join(""); }).catch(() => {});
  api("/api/events?since=0").then(r => { seq = r.seq; for (const e of r.events) if (e.type === "command") handle(e); poll(); }).catch(poll);
  // Fill the frame windows with the thread the dump was written for.
  faultingThread();
  loadReports();
  for (const p of Object.keys(PANES)) if (isShown(p)) onShow(p);
})();
