// ---- What happens when a window comes into view ----
function onShow(p) {
  if (!INFO.open) return;
  if (p === "threads") loadThreads();
  if (p === "modules" && !modulesLoaded) loadModules();
  if (p === "reports") loadReports();
  if (FRAME_PANES.includes(p)) loadFramePane(p);
  if (p === "claude") { unseen = 0; const b = $("claude-badge"); if (b) b.hidden = true; }
  const view = { map: "map", threads: "threads", stack: "threads", memory: "memory", reports: "reports", modules: "modules", command: "console", claude: "claude" }[p];
  if (view) report({ view });
}
