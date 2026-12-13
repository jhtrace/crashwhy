// ---- Keyboard ----
document.addEventListener("keydown", e => {
  const k = e.key.toLowerCase();
  if ((e.ctrlKey || e.metaKey) && k === "o") { e.preventDefault(); if (INFO.can_open !== false) openBackstage("open"); }
  else if (e.key === "Escape") { if ($("browse").classList.contains("on")) $("browse").classList.remove("on"); else closeBackstage(); }
  else if (!INFO.open) return;
  else if (e.key === "F6" || ((e.ctrlKey || e.metaKey) && e.key === "Enter")) { e.preventDefault(); activate("command"); $("console-in").focus(); }
  else if ((e.ctrlKey || e.metaKey) && k === "g") { e.preventDefault(); activate("memory"); $("mem-addr").focus(); $("mem-addr").select(); }
  else if ((e.ctrlKey || e.metaKey) && e.shiftKey && k === "m") { e.preventDefault(); if (FOCUSED) toggleMax(FOCUSED); }
});
