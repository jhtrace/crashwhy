// ---- Notes (the person's own) ----
let notesTimer = null;
$("user-notes").oninput = () => {
  $("notes-state").textContent = "Saving...";
  clearTimeout(notesTimer);
  notesTimer = setTimeout(() => api("/api/usernotes", { text: $("user-notes").value }).then(() => { $("notes-state").textContent = "Saved."; }).catch(e => { $("notes-state").textContent = "Not saved: " + e.message; }), 600);
};
