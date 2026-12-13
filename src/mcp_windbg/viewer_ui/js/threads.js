// ---- Threads and frames ----
let threadsLoaded = false, THREADS = [], currentThread = null, threadsPromise = null;
function loadThreads() { return threadsPromise = threadsPromise || readThreads(); }
async function readThreads() {
  threadsLoaded = true;
  $("thread-list").innerHTML = "<div class='item muted'>Reading threads...</div>";
  try { THREADS = await api("/api/threads"); } catch (e) { $("thread-list").innerHTML = `<div class="item err">${esc(e.message)}</div>`; return; }
  renderThreads();
}
function renderThreads() {
  const f = $("thread-filter").value.toLowerCase();
  $("thread-list").innerHTML = THREADS.filter(t => !f || (t.title + " " + t.label + " " + (t.top || "")).toLowerCase().includes(f)).map(t =>
    `<div class="item${t.event ? " event" : ""}${t.id === currentThread ? " on" : ""}" data-id="${esc(t.id)}"><div class="t">${esc(t.title)}</div><div class="s">${esc(t.label || "")}${t.top ? " · " + esc(t.top) : ""}</div></div>`).join("");
  for (const el of $("thread-list").children) if (el.dataset.id) el.onclick = () => openThread(el.dataset.id);
}
$("thread-filter").oninput = renderThreads;
async function faultingThread() {
  await loadThreads();
  const t = THREADS.find(x => x.event) || THREADS[0];
  if (t) openThread(t.id); else toast("No threads in this dump");
}
// A request the debugger is slow on says so and keeps counting, so the page never looks stuck.
function waiting(el, what, html) {
  const t0 = Date.now();
  const draw = () => {
    if (!el.dataset.wait) return clearInterval(h);
    const s = Math.round((Date.now() - t0) / 1000);
    const msg = `${esc(what)}...${s >= 2 ? ` ${s} s` : ""}${s >= 10 ? " <span class='muted'>(the debugger is busy: loading symbols, or another window's request is ahead of this one)</span>" : ""}`;
    el.innerHTML = html ? html(msg) : msg;
  };
  const token = String(t0 + Math.random());
  el.dataset.wait = token;
  const h = setInterval(draw, 1000); draw();
  return () => { if (el.dataset.wait === token) { delete el.dataset.wait; } clearInterval(h); };
}
let FRAMES = [];
async function openThread(id, fn, frameN, full) {
  await loadThreads();
  currentThread = String(id);
  renderThreads();
  activate("stack");
  const t = THREADS.find(x => x.id === currentThread);
  const title = t ? t.title : "Thread " + id;
  $("stack-title").innerHTML = `<b>${esc(title)}</b> <span class="muted">${esc(t && t.label || "")}</span>`;
  $("st-thread").textContent = title;
  const asked = currentThread;
  const done = waiting($("stack-rows"), `Reading the stack of thread ${id}`, m => `<tr><td colspan="3" class="muted">${m}</td></tr>`);
  let frames;
  try { frames = await api(`/api/stack?thread=${encodeURIComponent(id)}${full ? "&full=1" : ""}`); }
  catch (e) { done(); if (asked === currentThread) $("stack-rows").innerHTML = `<tr><td colspan="3" class="err">${esc(e.message)}</td></tr>`; return; }
  done();
  if (asked !== currentThread) return; // the person clicked another thread meanwhile
  FRAMES = frames;
  const more = FRAMES.length && FRAMES[FRAMES.length - 1].more;
  $("stack-rows").innerHTML = FRAMES.map(f =>
    `<tr class="frame${f.user ? " user" : ""}" data-n="${f.n}"><td class="mono">${f.n}</td><td class="fn mono">${linkify(f.name)}</td><td class="mono muted">${esc(f.source ? f.source.split(/[\\/]/).pop() : f.module || "")}</td></tr>`).join("") +
    (more ? `<tr><td></td><td colspan="2"><button class="act" id="stack-full">Read the whole stack</button> <span class="muted">The triage kept the first ${FRAMES.length} frames.</span></td></tr>` : "");
  for (const r of $("stack-rows").querySelectorAll("tr.frame")) r.onclick = () => openFrame(id, FRAMES.find(f => f.n === +r.dataset.n));
  if (more) $("stack-full").onclick = () => openThread(id, null, currentFrame, true);
  const want = frameN != null ? FRAMES.find(f => f.n === +frameN) : fn ? FRAMES.find(f => f.function && (f.function === fn || f.function.endsWith("!" + fn) || f.name.startsWith(fn))) : FRAMES.find(f => f.user) || FRAMES.find(f => f.source);
  const first = want || FRAMES[0];
  if (first) openFrame(id, first);
}
