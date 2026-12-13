// ---- Settings kept across runs ----
let PREFS = {}, prefsTimer = null, prefsReady = false;
function savePrefs() {
  if (!prefsReady) return;
  clearTimeout(prefsTimer);
  prefsTimer = setTimeout(() => api("/api/prefs", { ...PREFS, layout: LAYOUT }).catch(() => {}), 400);
}
function validLayout(n) {
  const seen = new Set();
  const ok = x => x && (x.t === "g" ? Array.isArray(x.tabs) && x.tabs.every(p => PANES[p] && !seen.has(p) && seen.add(p)) :
    (x.t === "h" || x.t === "v") && Array.isArray(x.c) && Array.isArray(x.sizes) && x.c.length === x.sizes.length && x.c.every(ok));
  return ok(n);
}
function applyTheme() {
  const t = PREFS.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  document.documentElement.dataset.theme = t;
  $("set-theme").value = PREFS.theme || "";
}
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);
$("set-theme").onchange = () => { PREFS.theme = $("set-theme").value; applyTheme(); savePrefs(); };
$("set-reset").onclick = () => { resetLayout(); closeBackstage(); toast("Layout reset"); };
