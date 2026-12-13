let currentFrame = null, SEL = null;
// Each frame window reads only while it is on screen, and only once per frame: a hidden window
// costs the debugger nothing, and going back to a frame answers from what was read.
const FRAME_PANES = ["locals", "registers", "disassembly", "source", "watch"];
const FCACHE = new Map(), DRAWN = {};
function cached(key, fn) {
  if (!FCACHE.has(key)) { const pr = fn(); FCACHE.set(key, pr); pr.catch(() => FCACHE.delete(key)); }
  return FCACHE.get(key);
}
function openFrame(id, f) {
  currentFrame = f.n;
  SEL = { id: String(id), f };
  for (const r of $("stack-rows").querySelectorAll("tr.frame")) { r.classList.toggle("on", +r.dataset.n === f.n); if (+r.dataset.n === f.n) r.scrollIntoView({ block: "nearest" }); }
  const tt = THREADS.find(x => x.id === String(id));
  report({ view: "threads", thread: String(id), thread_title: tt ? tt.title : "", frame: f.n, function: f.function || f.name, source: f.source || "" });
  $("st-thread").textContent = `${tt ? tt.title : "Thread " + id}, frame ${f.n}: ${f.function || f.name}`;
  $("locals-title").textContent = `Locals in frame ${f.n}: ${f.function || f.name}`;
  $("regs-title").textContent = `Registers in frame ${f.n}`;
  $("src-title").textContent = f.source || "Source of the selected frame";
  for (const p of FRAME_PANES) { DRAWN[p] = null; if (isShown(p)) loadFramePane(p); }
}
const selKey = () => SEL ? `${SEL.id}/${SEL.f.n}` : "";
function loadFramePane(p) {
  if (!SEL || !INFO.open) { if (p === "watch") drawWatch(); return; }
  const key = selKey();
  if (DRAWN[p] === key) return;
  DRAWN[p] = key;
  const { id, f } = SEL;
  const fresh = () => selKey() === key; // drop answers for a frame no longer selected
  const q = `thread=${encodeURIComponent(id)}&frame=${f.n}`;
  const fail = el => e => { if (fresh()) el.innerHTML = `<span class="err">${esc(e.message)}</span>`; };
  if (p === "locals") {
    const done = waiting($("vars"), "Reading locals");
    cached(key + "/vars", () => api(`/api/vars?${q}`)).finally(done).then(v => { if (!fresh()) return; $("vars").innerHTML = v.length ? v.map(linkify).join("\n") : "<span class='muted'>None the debugger can show (optimized out or no symbols).</span>"; }).catch(fail($("vars")));
  } else if (p === "registers") {
    $("regs-grid").innerHTML = "";
    const done = waiting($("regs"), "Reading registers");
    cached(key + "/regs", () => api(`/api/registers?${q}`)).finally(done).then(r => { if (fresh()) drawRegisters(r); }).catch(fail($("regs")));
  } else if (p === "disassembly") {
    if (!$("asm-follow").checked) { DRAWN[p] = null; return; }
    const done = waiting($("asm"), "Disassembling");
    cached(key + "/asm", () => api(`/api/disassembly?${q}`)).finally(done).then(d => {
      if (!fresh() || !$("asm-follow").checked) return;
      $("asm-note").textContent = d.note || `Code around frame ${f.n}: ${f.function || f.name}`;
      $("asm-addr").value = "";
      drawAsm(d.lines, d.current);
    }).catch(fail($("asm")));
  } else if (p === "watch") {
    drawWatch();
  } else if (p === "source") {
    if (!f.source) { $("src").innerHTML = `<div class="muted" style="padding:8px 10px">No line information for this frame.</div>`; return; }
    const m = f.source.match(/^(.*):(\d+)$/);
    if (!m) return;
    $("src").innerHTML = `<div class="muted" style="padding:8px 10px">Reading...</div>`;
    cached("src/" + f.source, () => api(`/api/source?path=${encodeURIComponent(m[1])}&line=${m[2]}`)).then(s => {
      if (!fresh()) return;
      if (!s.found) { $("src").innerHTML = `<div style="padding:8px 10px"><code>${esc(f.source)}</code>: not found on this machine. Reopen the dump with its source folder (File &gt; Open, Source folders).</div>`; return; }
      const hit = +m[2], ret = f.n > 0;
      $("src-title").textContent = s.file + (ret ? "  (the call returns to this line; the call is usually the line above)" : "");
      $("src").innerHTML = `<pre class="mono out">${Object.entries(s.lines).map(([n, t]) =>
        `<span class="${+n === hit ? "hit" : ""}"><span class="muted">${String(n).padStart(5)}</span>  ${esc(t)}</span>`).join("\n")}</pre>`;
      const h = $("src").querySelector(".hit"); if (h) h.scrollIntoView({ block: "center" });
    }).catch(fail($("src")));
  }
}
function drawAsm(lines, current) {
  $("asm").innerHTML = lines.length ? lines.map((l, i) => i === current ? `<span class="cur">${linkify(l)}</span>` : linkify(l)).join("\n") : "<span class='muted'>No code at this address in the dump.</span>";
  const cur = $("asm").querySelector(".cur"); if (cur) $("asm").scrollTop = cur.offsetTop - $("asm").clientHeight / 2;
}
// Registers as a grid of name and value; each value that can be an address opens Memory.
function drawRegisters(lines) {
  if (!lines.length) { $("regs-grid").innerHTML = ""; $("regs").innerHTML = "<span class='muted'>The dump did not save registers for this frame.</span>"; return; }
  const cells = [], rest = [];
  for (const line of lines) {
    const pairs = [...line.matchAll(/\b([a-z][a-z0-9]{0,6})=([0-9a-f`]{4,17})\b/gi)];
    const gdb = line.match(/^\s*([a-z][a-z0-9_.]{0,8})\s+(0x[0-9a-f]+)\b/i);
    if (pairs.length) pairs.forEach(m => cells.push([m[1], m[2]]));
    else if (gdb) cells.push([gdb[1], gdb[2]]);
    else rest.push(line);
  }
  $("regs-grid").innerHTML = cells.map(([n, v]) => `<div><b>${esc(n)}</b> ${v.replace(/`/g, "").replace(/^0x/, "").length >= 6 ? `<a class="addr" data-addr="${esc(v.replace(/`/g, ""))}">${esc(v)}</a>` : esc(v)}</div>`).join("");
  $("regs").innerHTML = rest.map(linkify).join("\n");
}
$("asm-go").onclick = () => codeAt($("asm-addr").value);
$("asm-addr").onkeydown = e => { if (e.key === "Enter") codeAt($("asm-addr").value); };
$("asm-follow").onchange = () => { if ($("asm-follow").checked) { DRAWN.disassembly = null; loadFramePane("disassembly"); } };
async function codeAt(text) {
  text = String(text || "").trim();
  if (!text) return;
  activate("disassembly");
  $("asm-follow").checked = false;
  const done = waiting($("asm"), "Disassembling");
  try {
    const d = await api(`/api/code?address=${encodeURIComponent(text)}&count=48${SEL ? `&thread=${encodeURIComponent(SEL.id)}&frame=${SEL.f.n}` : ""}`);
    done();
    $("asm-note").textContent = `Code at ${d.address}${text !== d.address ? ` (${text})` : ""}`;
    drawAsm(d.lines, d.lines.findIndex(l => /^[0-9a-f`]{8,17}\s/i.test(l) || /^\s*0x[0-9a-f]+/i.test(l)));
  } catch (e) { done(); $("asm").innerHTML = `<span class="err">${esc(e.message)}</span>`; }
}
