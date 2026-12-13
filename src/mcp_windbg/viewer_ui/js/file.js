// ---- File: open, recent, close ----
let INFO = {};
function openBackstage(section) {
  $("backstage").classList.add("on");
  bsSection(typeof section === "string" ? section : "open");
}
function closeBackstage() { if (!INFO.open) return; $("backstage").classList.remove("on"); }
function bsSection(s) {
  for (const b of document.querySelectorAll("#backstage [data-bs]")) b.classList.toggle("on", b.dataset.bs === s);
  for (const p of document.querySelectorAll("#backstage [data-bsp]")) p.hidden = p.dataset.bsp !== s;
  if (s === "open") setTimeout(() => $("open-path").focus(), 0);
  if (s !== "settings") loadRecent();
}
for (const b of document.querySelectorAll("#backstage [data-bs]")) b.onclick = () => bsSection(b.dataset.bs);
$("bs-back").onclick = closeBackstage;
$("bs-close").onclick = closeDump;
const ago = t => { const s = Date.now() / 1000 - t; return s < 3600 ? `${Math.max(1, Math.round(s / 60))} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : new Date(t * 1000).toLocaleDateString(); };
async function loadRecent() {
  let list = [];
  try { list = await api("/api/recent"); } catch (e) { /* no list */ }
  const row = r => `<div class="r${r.exists ? "" : " gone"}" data-i="${list.indexOf(r)}" title="${r.exists ? "Open" : "This file is gone"}">${icon("dump")}<div style="min-width:0"><div class="n">${esc(r.path.split(/[\\/]/).pop())}</div><div class="p">${esc(r.path)}</div></div><div class="w">${r.kind ? esc(r.kind) + " · " : ""}${r.opened ? ago(r.opened) : ""}</div></div>`;
  $("recent-short").innerHTML = list.length ? list.slice(0, 5).map(row).join("") : `<div class="muted">Nothing yet. Dumps you open show here.</div>`;
  $("recent-all").innerHTML = list.length ? list.map(row).join("") : `<div class="muted">Nothing yet.</div>`;
  for (const el of document.querySelectorAll(".recent .r")) el.onclick = () => {
    const r = list[+el.dataset.i];
    if (!r.exists) { toast("That file is no longer there"); return; }
    fillOpen(r); bsSection("open"); doOpen();
  };
}
function fillOpen(r) {
  $("open-path").value = r.path || "";
  $("open-kind").value = r.kind || "";
  $("open-src").value = (r.source_dirs || []).join(";");
  $("open-sym").value = r.symbols || "";
  $("open-exe").value = r.executable || "";
  $("open-vmlinux").value = r.vmlinux || "";
  if (r.kind || (r.source_dirs || []).length || r.symbols || r.executable || r.vmlinux) $("open-more").open = true;
}
let opening = false;
async function doOpen() {
  const path = $("open-path").value.trim().replace(/^"|"$/g, "");
  if (!path || opening) { if (!path) $("open-path").focus(); return; }
  opening = true;
  $("open-err").textContent = "";
  const started = Date.now();
  const box = $("opening");
  box.classList.add("on");
  const tick = () => { box.innerHTML = `<b>Opening ${esc(path.split(/[\\/]/).pop())}...</b> ${Math.round((Date.now() - started) / 1000)} s<br><span class="muted">The debugger reads the dump and runs the triage. The first time on Windows, symbols download from Microsoft and this can take a few minutes.</span>`; };
  tick(); const timer = setInterval(tick, 1000);
  for (const b of ["open-go", "open-browse"]) $(b).disabled = true;
  try {
    await api("/api/open", { path, kind: $("open-kind").value, source_dirs: $("open-src").value, symbols: $("open-sym").value, executable: $("open-exe").value, vmlinux: $("open-vmlinux").value });
    location.reload();
  } catch (e) {
    $("open-err").textContent = `Could not open the dump: ${e.message}`;
    box.classList.remove("on");
  } finally {
    clearInterval(timer); opening = false;
    for (const b of ["open-go", "open-browse"]) $(b).disabled = false;
  }
}
$("open-go").onclick = doOpen;
$("open-path").onkeydown = e => { if (e.key === "Enter") doOpen(); };
async function closeDump() {
  if (!INFO.open || !INFO.can_open) return;
  try { await api("/api/close", {}); location.reload(); } catch (e) { toast(e.message); }
}
$("open-native").onclick = async () => {
  try { const r = await api("/api/pick", {}); if (r.path) { $("open-path").value = r.path; doOpen(); } } catch (e) { toast(e.message); }
};

// The folder browser: the page cannot read a path from the browser's own file picker.
let BR = null, brPick = null;
async function browse(dir) {
  try { BR = await api(`/api/browse?dir=${encodeURIComponent(dir || "")}`); }
  catch (e) { toast(e.message); if (BR) return; BR = { dir: dir || "", entries: [], roots: [] }; }
  brPick = null;
  $("br-dir").value = BR.dir;
  $("br-roots").innerHTML = (BR.roots || []).map(r => `<button class="act" data-root="${esc(r)}">${esc(r)}</button>`).join("");
  for (const b of $("br-roots").children) b.onclick = () => browse(b.dataset.root);
  renderBrowse();
}
const size = n => n < 1024 ? `${n} B` : n < 1 << 20 ? `${(n / 1024).toFixed(0)} KB` : n < 1 << 30 ? `${(n / (1 << 20)).toFixed(1)} MB` : `${(n / (1 << 30)).toFixed(2)} GB`;
function renderBrowse() {
  const all = $("br-all").checked;
  const list = BR.entries.filter(e => e.dir || e.dump || all);
  $("br-files").innerHTML = list.length ? list.map((e, i) => `<div class="f${e.dir || e.dump ? "" : " other"}${brPick === e.name ? " on" : ""}" data-n="${esc(e.name)}" data-d="${e.dir ? 1 : ""}">${icon(e.dir ? "folder" : e.dump ? "dump" : "file", e.dump ? "ico-bad" : "")}<span>${esc(e.name)}</span><span class="sz">${e.dir ? "" : size(e.size)}</span></div>`).join("")
    : `<div class="muted" style="padding:10px 12px">No dumps in this folder.${all ? "" : " Tick All files to see everything."}</div>`;
  for (const el of $("br-files").children) {
    if (!el.dataset.n) continue;
    const join = () => BR.dir.replace(/[\\/]$/, "") + BR.sep + el.dataset.n;
    el.onclick = () => { if (el.dataset.d) return browse(join()); brPick = el.dataset.n; $("br-name").value = el.dataset.n; renderBrowse(); };
    el.ondblclick = () => { if (!el.dataset.d) { $("br-name").value = el.dataset.n; brOpen(); } };
  }
}
function brOpen() {
  const name = $("br-name").value.trim();
  if (!name) return;
  const full = /^([a-zA-Z]:[\\/]|[\\/])/.test(name) ? name : BR.dir.replace(/[\\/]$/, "") + BR.sep + name;
  $("browse").classList.remove("on");
  $("open-path").value = full;
  doOpen();
}
function openBrowser() {
  $("browse").classList.add("on");
  const p = $("open-path").value.trim();
  browse(p ? p.replace(/[\\/][^\\/]*$/, "") : (PREFS.last_dir || ""));
}
$("open-browse").onclick = openBrowser;
$("br-all").onchange = renderBrowse;
$("br-up").onclick = () => BR && BR.parent && browse(BR.parent);
$("br-home").onclick = () => browse(BR && BR.home || "");
$("br-goto").onclick = () => browse($("br-dir").value);
$("br-dir").onkeydown = e => { if (e.key === "Enter") browse($("br-dir").value); };
$("br-name").onkeydown = e => { if (e.key === "Enter") brOpen(); };
$("br-open").onclick = brOpen;
$("br-cancel").onclick = $("br-x").onclick = () => $("browse").classList.remove("on");
