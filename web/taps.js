// After a button is tapped it switches off, so a double tap cannot send the form twice.
document.addEventListener("submit", e => {
  for (const button of e.target.querySelectorAll("button")) button.disabled = true;
});
// Coming back with the Back button shows the old page, so switch the buttons on again.
window.addEventListener("pageshow", e => {
  if (e.persisted) document.querySelectorAll("button:disabled").forEach(b => b.disabled = false);
});
