// ---- Watch ----
const watchList = () => (PREFS.watch = Array.isArray(PREFS.watch) ? PREFS.watch : []);
let watchTurn = 0;
async function drawWatch() {
  const list = watchList();
  const row = (e, i, v) => `<tr><td>${esc(e)}</td><td>${v}</td><td><button class="x" data-i="${i}" title="Remove">&#215;</button></td></tr>`;
  const paint = vals => {
    $("watch-rows").innerHTML = list.length ? list.map((e, i) => row(e, i, vals ? vals[i] : "<span class='muted'>...</span>")).join("")
      : `<tr><td colspan="3" class="muted" style="font-family:inherit">Add an expression above. It is read again for every frame you select.</td></tr>`;
    for (const b of $("watch-rows").querySelectorAll(".x")) b.onclick = () => { list.splice(+b.dataset.i, 1); savePrefs(); DRAWN.watch = null; drawWatch(); };
  };
  paint(null);
  if (!list.length || !INFO.open) return;
  const turn = ++watchTurn;
  try {
    const r = await api("/api/watch", { thread: SEL ? SEL.id : "", frame: SEL ? SEL.f.n : 0, exprs: list });
    if (turn !== watchTurn) return;
    paint(r.map(x => x.error != null ? `<span class="err">${esc(x.error)}</span>` : linkify(x.value)));
  } catch (e) { if (turn === watchTurn) paint(list.map(() => `<span class="err">${esc(e.message)}</span>`)); }
}
function addWatch() {
  const e = $("watch-in").value.trim();
  if (!e) return;
  watchList().push(e); $("watch-in").value = ""; savePrefs();
  activate("watch"); DRAWN.watch = null; drawWatch();
}
$("watch-add").onclick = addWatch;
$("watch-in").onkeydown = e => { if (e.key === "Enter") addWatch(); };
