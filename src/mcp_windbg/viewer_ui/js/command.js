// ---- Command ----
const history = []; let hpos = 0;
$("console-form").onsubmit = e => {
  e.preventDefault();
  const cmd = $("console-in").value.trim();
  if (!cmd || !INFO.open) return;
  $("console-in").value = "";
  runCommand(cmd);
};
async function runCommand(cmd, batch) {
  history.push(cmd); hpos = history.length;
  report({ view: "console", console: cmd });
  const out = $("console-out");
  out.insertAdjacentHTML("beforeend", `<span class="cmd">${esc($("prompt").textContent)} ${esc(cmd)}</span>\n`);
  out.scrollTop = out.scrollHeight;
  try { const r = await api("/api/command", { command: cmd }); out.insertAdjacentHTML("beforeend", (r.ran ? `<span class="ran">(${esc(r.ran)})</span>\n` : "") + linkify(r.output) + "\n"); }
  catch (err) { out.insertAdjacentHTML("beforeend", `<span class="err">${esc(err.message)}</span>\n`); }
  out.scrollTop = out.scrollHeight;
  if (!batch) frameWindowsStale();
}
// A command can change what the frame windows would show (.reload, .sympath, .frame...):
// forget what they read and let the visible ones read again.
function frameWindowsStale() {
  FCACHE.clear();
  for (const p of FRAME_PANES) { DRAWN[p] = null; if (isShown(p)) loadFramePane(p); }
}
$("console-in").onkeydown = e => {
  if (e.key === "ArrowUp" && hpos > 0) { $("console-in").value = history[--hpos]; e.preventDefault(); }
  if (e.key === "ArrowDown") { hpos = Math.min(history.length, hpos + 1); $("console-in").value = history[hpos] || ""; e.preventDefault(); }
};
