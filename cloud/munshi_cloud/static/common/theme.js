// Light, dark, or whatever the computer is set to. Kept per device: the shop PC and a phone can differ.
// "system" removes data-theme so tokens.css follows prefers-color-scheme. A page can set <html data-theme-default="dark"> (the
// developer portal) to start dark until the person picks something else.
const KEY = "munshi.theme";
const CHOICES = ["system", "light", "dark"];
const root = document.documentElement;

export function getTheme() {
  try { const saved = localStorage.getItem(KEY); if (CHOICES.includes(saved)) return saved; } catch { /* storage blocked: use the default */ }
  return CHOICES.includes(root.dataset.themeDefault) ? root.dataset.themeDefault : "system";
}

function applyTheme(choice = getTheme()) {
  if (choice === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", choice);
}

export function setTheme(choice) {
  const next = CHOICES.includes(choice) ? choice : "system";
  try { localStorage.setItem(KEY, next); } catch { /* storage unavailable: the choice lasts this session */ }
  applyTheme(next);
}

// Another tab on this device changed the choice.
addEventListener("storage", (e) => { if (e.key === KEY) applyTheme(); });

applyTheme();
