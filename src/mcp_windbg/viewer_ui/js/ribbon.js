// ---- Ribbon ----
const RIBBONS = {
  home: () => `
    <div class="rgroup"><div class="items">
      ${big("open", "Open", "act-open", "Open a dump (Ctrl+O)")}${big("close", "Close", "act-close", "Close this dump", !INFO.open || !INFO.can_open)}
    </div><div class="label">Dump</div></div>
    <div class="rgroup"><div class="items">
      ${big("bolt", "Faulting<br>thread", "act-fault", "The thread the dump was written for", !INFO.open, "ico-bad")}
      <div class="rcol">${small("map", "Crash map", "act-map")}${small("analyze", "Automatic analysis", "act-analyze")}${small("command", "Command", "act-cmd")}</div>
    </div><div class="label">Investigate</div></div>
    <div class="rgroup"><div class="items">
      <div class="rcol">${small("stack", "Stack", "act-v-stack")}${small("locals", "Locals", "act-v-locals")}${small("regs", "Registers", "act-v-registers")}</div>
      <div class="rcol">${small("asm", "Disassembly", "act-v-disassembly")}${small("source", "Source", "act-v-source")}${small("memory", "Memory", "act-v-memory")}</div>
      <div class="rcol">${small("eye", "Watch", "act-v-watch")}${small("script", "Script", "act-v-script")}${small("notes", "Notes", "act-v-notes")}</div>
    </div><div class="label">Frame</div></div>
    <div class="rgroup"><div class="items"><div class="rcol">${QUICK.slice(0, 3).map(c => quick(c)).join("")}</div><div class="rcol">${QUICK.slice(3).map(c => quick(c)).join("")}</div></div><div class="label">Quick commands</div></div>
    <div class="rgroup"><div class="items">${big("layout", "Reset<br>layout", "act-reset", "Put every window back where it starts")}</div><div class="label">Layout</div></div>`,
  view: () => `
    <div class="rgroup"><div class="items">
      ${Object.entries(PANES).map(([p, d]) => `<button class="rbig${isOpen(p) ? " on" : ""}" data-v="${p}" title="${isOpen(p) ? "Show" : "Open"} ${esc(d.title)}">${icon(d.icon)}<span>${esc(d.title)}</span></button>`).join("")}
    </div><div class="label">Windows</div></div>
    <div class="rgroup"><div class="items">${big("layout", "Reset<br>layout", "act-reset")}${big("theme", "Theme", "act-theme", "Light or dark")}</div><div class="label">Layout</div></div>`,
  memory: () => `
    <div class="rgroup"><div class="items"><div class="rcol" style="gap:4px">
      <div class="rfield">Address <input id="rb-addr" size="22" placeholder="0x..." spellcheck="false" value="${esc(memAt || "")}"></div>
      <div class="rfield">Bytes&nbsp;&nbsp;&nbsp; <input id="rb-len" type="number" min="16" max="4096" step="16" style="width:7em" value="${esc($("mem-len").value)}"></div>
    </div>${big("go", "Show", "act-mem-go", "", !INFO.open, "ico-accent")}</div><div class="label">Go to</div></div>
    <div class="rgroup"><div class="items"><div class="rcol">${small("back", "Back", "act-mem-back")}${small("up", "Earlier", "act-mem-prev")}${small("down", "Later", "act-mem-next")}</div></div><div class="label">Move</div></div>
    <div class="rgroup"><div class="items"><div class="rcol">${["rsp", "rip", "rbp"].map(r => small("memory", "At @" + r, "act-mem-reg", "", r)).join("")}</div></div><div class="label">Registers</div></div>`,
  analysis: () => `
    <div class="rgroup"><div class="items">${big("map", "Crash<br>map", "act-map")}${big("bolt", "Faulting<br>thread", "act-fault", "", !INFO.open, "ico-bad")}</div><div class="label">Overview</div></div>
    <div class="rgroup"><div class="items">${REPORTS.length ? REPORTS.map(r => `<button class="rbig" data-report="${esc(r.id)}" title="${esc(r.about)}">${icon("report")}<span>${esc(r.title)}</span></button>`).join("") : `<span class="muted" style="padding:10px">${INFO.open ? "Reading the list..." : "Open a dump first."}</span>`}</div><div class="label">Reports</div></div>
    <div class="rgroup"><div class="items">${big("modules", "Modules", "act-v-modules")}${big("claude", "Claude", "act-v-claude")}</div><div class="label">More</div></div>`,
};
function big(ic, label, id, title = "", disabled = false, cls = "") { return `<button class="rbig" id="${id}" title="${esc(title || label.replace(/<br>/g, " "))}"${disabled ? " disabled" : ""}>${icon(ic, cls)}<span style="text-align:center;line-height:1.15">${label}</span></button>`; }
function small(ic, label, id, title = "", data = "") { return `<button class="rsmall" ${id === "act-mem-reg" ? `data-reg="${data}"` : `id="${id}"`} title="${esc(title || label)}"${!INFO.open && id !== "act-reset" ? " disabled" : ""}>${icon(ic)}<span>${esc(label)}</span></button>`; }
// WinDbg commands; on Linux dumps the console reads them as gdb or drgn.
const QUICK = [["k", "Stack (k)"], ["r", "Registers (r)"], ["~", "Threads (~)"], ["lm", "Modules (lm)"], [".lastevent", "Last event"], ["!analyze -v", "!analyze -v"]];
const quick = ([cmd, label]) => `<button class="rsmall" data-cmd="${esc(cmd)}" title="Run ${esc(cmd)} in Command"${INFO.open ? "" : " disabled"}>${icon("command")}<span>${esc(label)}</span></button>`;
let RIBBON = "home";
function renderRibbon() {
  for (const b of document.querySelectorAll("#ribbon-tabs [data-rt]")) b.classList.toggle("on", b.dataset.rt === RIBBON);
  $("ribbon").innerHTML = RIBBONS[RIBBON]();
  const on = (id, fn) => { const el = $(id); if (el) el.onclick = fn; };
  on("act-open", openBackstage); on("act-close", closeDump); on("act-fault", faultingThread);
  on("act-map", () => activate("map")); on("act-analyze", () => openReport("analyze")); on("act-cmd", () => { activate("command"); $("console-in").focus(); });
  on("act-reset", resetLayout); on("act-theme", () => { PREFS.theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; applyTheme(); savePrefs(); });
  for (const p of Object.keys(PANES)) on("act-v-" + p, () => activate(p));
  on("act-mem-go", () => { $("mem-len").value = $("rb-len").value; showMemory($("rb-addr").value); });
  const ra = $("rb-addr"); if (ra) ra.onkeydown = e => { if (e.key === "Enter") { $("mem-len").value = $("rb-len").value; showMemory(ra.value); } };
  on("act-mem-back", () => $("mem-back").click()); on("act-mem-prev", () => $("mem-prev").click()); on("act-mem-next", () => $("mem-next").click());
  for (const b of $("ribbon").querySelectorAll("[data-reg]")) b.onclick = () => memAtRegister(b.dataset.reg);
  for (const b of $("ribbon").querySelectorAll("[data-v]")) b.onclick = () => { if (isShown(b.dataset.v) && RIBBON === "view") closePane(b.dataset.v); else activate(b.dataset.v); };
  for (const b of $("ribbon").querySelectorAll("[data-report]")) b.onclick = () => openReport(b.dataset.report);
  for (const b of $("ribbon").querySelectorAll("[data-cmd]")) b.onclick = () => { activate("command"); runCommand(b.dataset.cmd); };
}
function renderViewRibbon() { if (RIBBON === "view") renderRibbon(); }
for (const b of document.querySelectorAll("#ribbon-tabs [data-rt]")) b.onclick = () => { RIBBON = b.dataset.rt; renderRibbon(); };
$("rt-file").onclick = openBackstage;
