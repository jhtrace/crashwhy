// ---- What the person looks at, for an assistant that asks ----
let STATE = {};
function report(part) {
  if (!INFO.open) return;
  STATE = part.view && part.view !== STATE.view ? { ...part } : { ...STATE, ...part };
  api("/api/state", STATE).catch(() => {});
}
document.addEventListener("mouseup", () => {
  const t = String(window.getSelection() || "").trim();
  if (t && t.length < 4000) report({ selection: t });
});

// The crash map asks for a thread or an address.
window.addEventListener("message", e => {
  if (e.source !== $("map").contentWindow || !e.data) return;
  if (e.data.type === "thread") openThread(e.data.thread, e.data.function);
  if (e.data.type === "memory") showMemory(e.data.address);
});
