// ---- Script ----
let scriptTimer = null, scriptRunning = false;
$("script").oninput = () => { PREFS.script = $("script").value; clearTimeout(scriptTimer); scriptTimer = setTimeout(savePrefs, 600); };
async function runScript(text) {
  if (scriptRunning || !INFO.open) return;
  const cmds = text.split(/\r?\n/).map(l => l.trim()).filter(l => l && !l.startsWith("#") && !l.startsWith("$$"));
  if (!cmds.length) return;
  scriptRunning = true;
  activate("command");
  try { for (const c of cmds) await runCommand(c, true); } finally { scriptRunning = false; frameWindowsStale(); }
}
$("script-run").onclick = () => runScript($("script").value);
$("script-sel").onclick = () => { const t = $("script"); runScript(t.value.slice(t.selectionStart, t.selectionEnd) || t.value.split("\n")[t.value.slice(0, t.selectionStart).split("\n").length - 1]); };
