// Light, dark, or whatever the computer is set to. Kept per device: the shop PC and a phone can differ.
const KEY = "munshi.theme";
const CHOICES = ["system", "light", "dark"];

export function getTheme() {
  try { const saved = localStorage.getItem(KEY); return CHOICES.includes(saved) ? saved : "system"; } catch { return "system"; }
}

export function applyTheme(choice = getTheme()) {
  if (choice === "system") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", choice);
}

export function setTheme(choice) {
  const next = CHOICES.includes(choice) ? choice : "system";
  try { localStorage.setItem(KEY, next); } catch { /* storage unavailable: the choice lasts this session */ }
  applyTheme(next);
}

applyTheme();
