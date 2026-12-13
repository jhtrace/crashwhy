// ---- Modules ----
let modulesLoaded = false, MODULES = [];
async function loadModules() {
  modulesLoaded = true;
  $("mod-rows").innerHTML = "<tr><td class='muted' colspan='5'>Reading modules...</td></tr>";
  try { MODULES = await api("/api/modules"); } catch (e) { $("mod-rows").innerHTML = `<tr><td class="err" colspan="5">${esc(e.message)}</td></tr>`; return; }
  renderModules();
}
const KIND = { yours: "yours", vendor: "other vendor", system: "system" };
const order = { yours: 0, vendor: 1, system: 2 };
function renderModules() {
  const f = $("mod-filter").value.toLowerCase();
  $("mod-rows").innerHTML = MODULES.filter(m => !f || m.name.toLowerCase().includes(f)).sort((a, b) => (order[a.kind] ?? 3) - (order[b.kind] ?? 3) || a.name.localeCompare(b.name)).map(m =>
    `<tr><td class="mono">${esc(m.name)}</td><td><span class="kind ${esc(m.kind)}">${esc(KIND[m.kind] || m.kind)}</span></td><td class="mono">${m.start ? linkify(m.start) : ""}</td><td class="mono">${esc(m.end)}</td><td class="muted" style="font-size:12px">${esc(m.symbols || m.path || "")}</td></tr>`).join("");
}
$("mod-filter").oninput = renderModules;
