// ---- Panes and the dock ----
const PANES = {
  map: { title: "Crash map", icon: "map" }, command: { title: "Command", icon: "command" }, threads: { title: "Threads", icon: "thread" },
  stack: { title: "Stack", icon: "stack" }, locals: { title: "Locals", icon: "locals" }, registers: { title: "Registers", icon: "regs" },
  disassembly: { title: "Disassembly", icon: "asm" }, source: { title: "Source", icon: "source" }, memory: { title: "Memory", icon: "memory" },
  modules: { title: "Modules", icon: "modules" }, reports: { title: "Reports", icon: "report" }, notes: { title: "Notes", icon: "notes" },
  watch: { title: "Watch", icon: "eye" }, script: { title: "Script", icon: "script" }, claude: { title: "Claude", icon: "claude" },
};
let uidN = 0;
const uid = () => "g" + (++uidN) + Math.random().toString(36).slice(2, 6);
const G = (tabs, active) => ({ t: "g", id: uid(), tabs, active: active || tabs[0] });
const S = (dir, sizes, c) => ({ t: dir, sizes, c });
function defaultLayout() {
  return S("v", [64, 36], [
    S("h", [31, 39, 30], [G(["source", "map", "script", "reports", "modules"], "map"), G(["command", "claude"]), S("v", [58, 42], [G(["memory"]), G(["registers", "notes"])])]),
    S("h", [50, 50], [G(["disassembly"]), G(["stack", "threads", "locals", "watch"])]),
  ]);
}
let LAYOUT = defaultLayout(), MAXED = null, FOCUSED = null;
const HOME = {}; // pane -> group id it was last in, to reopen it there

function groups(n = LAYOUT, out = []) { if (!n) return out; if (n.t === "g") out.push(n); else n.c.forEach(c => groups(c, out)); return out; }
function groupOf(pane) { return groups().find(g => g.tabs.includes(pane)); }
function findParent(target, n = LAYOUT, parent = null) {
  if (n === target) return parent;
  if (n.t !== "g") for (const c of n.c) { const p = findParent(target, c, n); if (p !== undefined) return p; }
  return undefined;
}
function replaceNode(old, neu) {
  const p = findParent(old);
  if (!p) { LAYOUT = neu; return; }
  p.c[p.c.indexOf(old)] = neu;
}
// Drop empty groups, unwrap one-child splits, merge a split into a parent of the same direction.
function normalize(n) {
  if (!n) return null;
  if (n.t === "g") return n.tabs.length ? n : null;
  const kids = [], sizes = [];
  n.c.forEach((c, i) => {
    const k = normalize(c);
    if (!k) return;
    if (k.t === n.t) { const tot = k.sizes.reduce((a, b) => a + b, 0); k.c.forEach((cc, j) => { kids.push(cc); sizes.push(n.sizes[i] * k.sizes[j] / tot); }); }
    else { kids.push(k); sizes.push(n.sizes[i]); }
  });
  if (!kids.length) return null;
  if (kids.length === 1) return kids[0];
  const tot = sizes.reduce((a, b) => a + b, 0);
  return { t: n.t, c: kids, sizes: sizes.map(s => s * 100 / tot) };
}
function tidy() {
  LAYOUT = normalize(LAYOUT);
  if (!LAYOUT) LAYOUT = G(["command"]);
  if (MAXED && !groups().some(g => g.id === MAXED)) MAXED = null;
}

function render() {
  const dock = $("dock");
  for (const p of Object.keys(PANES)) if (p !== "map") $("store").appendChild($("v-" + p)); // keep panes alive while the tree is rebuilt
  dock.querySelectorAll(":scope > .node").forEach(n => n.remove());
  const root = build(LAYOUT);
  root.classList.add("node");
  dock.insertBefore(root, $("backstage"));
  for (const p of Object.keys(PANES)) $("v-" + p).classList.toggle("on", !!groups().find(g => g.active === p));
  placeMap();
  renderViewRibbon();
  savePrefs();
  if (typeof loadFramePane === "function") for (const p of FRAME_PANES) if (isShown(p)) loadFramePane(p);
}
function placeMap() {
  const pane = $("v-map"), slot = document.querySelector("#dock .map-slot");
  if (pane.parentNode !== $("dock")) $("dock").insertBefore(pane, $("backstage"));
  pane.classList.add("floating");
  const g = groupOf("map");
  const hidden = !slot || !g || g.active !== "map" || (MAXED && MAXED !== g.id);
  pane.classList.toggle("on", !hidden);
  if (hidden) return;
  const d = $("dock").getBoundingClientRect(), r = slot.getBoundingClientRect();
  Object.assign(pane.style, { left: r.left - d.left + "px", top: r.top - d.top + "px", width: r.width + "px", height: r.height + "px" });
  pane.classList.toggle("over-max", MAXED === g.id);
}
addEventListener("resize", placeMap);
function build(n) {
  if (n.t === "g") return buildGroup(n);
  const el = document.createElement("div");
  el.className = "split " + n.t;
  n.c.forEach((c, i) => {
    if (i) {
      const gut = document.createElement("div"); gut.className = "gutter";
      gut.onmousedown = e => dragGutter(e, n, i, el);
      el.appendChild(gut);
    }
    const cell = document.createElement("div"); cell.className = "cell";
    cell.style.flex = `${n.sizes[i]} 1 0`;
    cell.appendChild(build(c));
    el.appendChild(cell);
  });
  return el;
}
function dragGutter(e, n, i, el) {
  e.preventDefault();
  const horiz = n.t === "h", total = horiz ? el.clientWidth : el.clientHeight;
  const start = horiz ? e.clientX : e.clientY, a0 = n.sizes[i - 1], b0 = n.sizes[i];
  const sum = n.sizes.reduce((a, b) => a + b, 0);
  const cells = [...el.children].filter(c => c.classList.contains("cell"));
  e.target.classList.add("drag");
  const move = ev => {
    const d = ((horiz ? ev.clientX : ev.clientY) - start) / total * sum;
    const min = sum * 0.06;
    const a = Math.max(min, Math.min(a0 + b0 - min, a0 + d));
    n.sizes[i - 1] = a; n.sizes[i] = a0 + b0 - a;
    cells[i - 1].style.flex = `${n.sizes[i - 1]} 1 0`; cells[i].style.flex = `${n.sizes[i]} 1 0`;
    placeMap();
  };
  const up = () => { e.target.classList.remove("drag"); removeEventListener("mousemove", move); removeEventListener("mouseup", up); savePrefs(); };
  addEventListener("mousemove", move); addEventListener("mouseup", up);
}
let DRAG = null;
function buildGroup(g) {
  const el = document.createElement("div");
  el.className = "group" + (MAXED === g.id ? " max" : "") + (FOCUSED === g.id ? " focus" : "");
  el.dataset.g = g.id;
  const bar = document.createElement("div"); bar.className = "tabbar";
  const tabs = document.createElement("div"); tabs.className = "tabs";
  for (const p of g.tabs) {
    const t = document.createElement("div");
    t.className = "tab" + (p === g.active ? " on" : "");
    t.draggable = true; t.dataset.p = p; t.title = PANES[p].title + " (drag to move)";
    t.innerHTML = `<span>${esc(PANES[p].title)}</span>${p === "claude" ? '<span class="badge" id="claude-badge" hidden></span>' : ""}<button class="x" title="Close">&#215;</button>`;
    t.onmousedown = e => { if (!e.target.closest(".x")) activate(p); };
    t.querySelector(".x").onclick = e => { e.stopPropagation(); closePane(p); };
    t.onauxclick = e => { if (e.button === 1) closePane(p); };
    t.ondragstart = e => { DRAG = p; document.body.classList.add("dragging"); e.dataTransfer.setData("text/plain", p); e.dataTransfer.effectAllowed = "move"; };
    t.ondragend = () => { DRAG = null; document.body.classList.remove("dragging"); hideDrop(); };
    tabs.appendChild(t);
  }
  bar.appendChild(tabs);
  const btns = document.createElement("div"); btns.className = "gbtns";
  btns.innerHTML = `<button class="gbtn" data-a="max" title="${MAXED === g.id ? "Restore" : "Maximize"} (Ctrl+Shift+M)">${icon(MAXED === g.id ? "restore" : "max")}</button><button class="gbtn" data-a="close" title="Close ${esc(PANES[g.active] ? PANES[g.active].title : "")}">${icon("close")}</button>`;
  btns.querySelector('[data-a=max]').onclick = () => toggleMax(g.id);
  btns.querySelector('[data-a=close]').onclick = () => closePane(g.active);
  bar.appendChild(btns);
  bar.ondblclick = e => { if (!e.target.closest("button")) toggleMax(g.id); };
  const body = document.createElement("div"); body.className = "gbody";
  for (const p of g.tabs) {
    if (p === "map") { const slot = document.createElement("div"); slot.className = "map-slot"; slot.style.cssText = "position:absolute;inset:0"; body.appendChild(slot); }
    else body.appendChild($("v-" + p));
  }
  const zone = document.createElement("div"); zone.className = "dropzone"; el.appendChild(zone);
  el.append(bar, body, zone);
  el.addEventListener("mousedown", () => setFocus(g.id), true);
  // Docking: drop a tab in the middle to add it here, on an edge to split this window.
  const where = e => {
    const r = body.getBoundingClientRect();
    if (e.clientY < r.top) return "center";
    const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
    const edge = Math.min(x, 1 - x, y, 1 - y);
    if (edge > 0.25) return "center";
    return edge === x ? "left" : edge === 1 - x ? "right" : edge === y ? "top" : "bottom";
  };
  el.ondragover = e => {
    if (!DRAG) return;
    e.preventDefault(); e.dataTransfer.dropEffect = "move";
    const w = where(e), r = el.getBoundingClientRect(), br = body.getBoundingClientRect();
    const top = br.top - r.top, h = br.height, wd = r.width;
    const box = { center: [top, 0, wd, h], left: [top, 0, wd / 2, h], right: [top, wd / 2, wd / 2, h], top: [top, 0, wd, h / 2], bottom: [top + h / 2, 0, wd, h / 2] }[w];
    hideDrop();
    Object.assign(zone.style, { display: "block", top: box[0] + "px", left: box[1] + "px", width: box[2] + "px", height: box[3] + "px" });
  };
  el.ondragleave = e => { if (!el.contains(e.relatedTarget)) zone.style.display = "none"; };
  el.ondrop = e => { if (!DRAG) return; e.preventDefault(); const p = DRAG; DRAG = null; document.body.classList.remove("dragging"); hideDrop(); dockPane(p, g, where(e)); };
  return el;
}
function hideDrop() { document.querySelectorAll(".dropzone").forEach(z => z.style.display = "none"); }
function detach(p) {
  const g = groupOf(p);
  if (!g) return;
  g.tabs = g.tabs.filter(x => x !== p);
  if (g.active === p) g.active = g.tabs[0];
  HOME[p] = g.id;
}
function dockPane(p, target, w) {
  const src = groupOf(p);
  if (w === "center") {
    if (src === target) { activate(p); return; }
    detach(p); target.tabs.push(p); target.active = p;
  } else {
    if (src === target && target.tabs.length === 1) return;
    detach(p);
    const ng = G([p]);
    const dir = w === "left" || w === "right" ? "h" : "v";
    const first = w === "left" || w === "top";
    const parent = findParent(target);
    if (parent && parent.t === dir) {
      const i = parent.c.indexOf(target), half = parent.sizes[i] / 2;
      parent.sizes[i] = half;
      parent.c.splice(first ? i : i + 1, 0, ng); parent.sizes.splice(first ? i : i + 1, 0, half);
    } else replaceNode(target, S(dir, [50, 50], first ? [ng, target] : [target, ng]));
    FOCUSED = ng.id;
  }
  tidy(); render();
}
function closePane(p) {
  detach(p);
  tidy(); render();
}
function activate(p) {
  let g = groupOf(p);
  if (!g) {
    g = groups().find(x => x.id === HOME[p]);
    if (!g) {
      // Reopen next to a pane it usually sits with, else in the biggest window.
      const def = groups(defaultLayout()).find(x => x.tabs.includes(p));
      g = def && def.tabs.map(groupOf).find(Boolean);
      g = g || groups()[0];
    }
    g.tabs.push(p);
  }
  const changed = g.active !== p || !$("v-" + p).isConnected || !$("v-" + p).closest("#dock");
  g.active = p;
  setFocus(g.id, true);
  if (changed) render(); else renderViewRibbon();
  onShow(p);
}
function setFocus(id, quiet) {
  if (FOCUSED === id) return;
  FOCUSED = id;
  document.querySelectorAll(".group").forEach(el => el.classList.toggle("focus", el.dataset.g === id));
}
function toggleMax(id) { MAXED = MAXED === id ? null : id; render(); }
function isOpen(p) { return !!groupOf(p); }
function isShown(p) { const g = groupOf(p); return !!g && g.active === p; }
function resetLayout() { LAYOUT = defaultLayout(); MAXED = null; render(); }
