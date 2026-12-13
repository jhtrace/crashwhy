const TOKEN = "__TOKEN__";
const $ = id => document.getElementById(id);
const esc = s => String(s == null ? "" : s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
let inflight = 0;
async function api(path, body) {
  const quiet = path.startsWith("/api/events") || path.startsWith("/api/state") || path.startsWith("/api/prefs") || path.startsWith("/api/usernotes");
  if (!quiet) { inflight++; $("busy").classList.add("on"); }
  try {
    const res = await fetch(path, { method: body ? "POST" : "GET", headers: { "X-Token": TOKEN, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
    const data = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
    if (data && data.error) throw new Error(data.error);
    return data;
  } finally { if (!quiet && --inflight === 0) $("busy").classList.remove("on"); }
}
const toast = msg => { const t = $("toast"); t.textContent = msg; t.classList.add("on"); clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.remove("on"), 4000); };
// Any address in text becomes a link to the memory window.
const ADDR_RE = /\b(?:0x)?([0-9a-fA-F]{8}`[0-9a-fA-F]{8}|0x[0-9a-fA-F]{6,16}|[0-9a-fA-F]{12,16})\b/g;
const linkify = s => esc(s).replace(ADDR_RE, (m) => `<a class="addr" data-addr="${m.replace("`", "")}">${m}</a>`);
document.addEventListener("click", e => {
  const a = e.target.closest && e.target.closest("a.addr");
  if (a) { e.preventDefault(); showMemory(a.dataset.addr); }
});
