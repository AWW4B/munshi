// Interface language. English is the source: t("Some English text") returns the Urdu entry when one exists
// and the English text otherwise, so a missing translation never breaks a screen.
import { UR } from "/common/strings-ur.js";

const KEY = "munshi.lang";
let lang = "en";
try { lang = localStorage.getItem(KEY) || (navigator.language?.startsWith("ur") ? "ur" : "en"); } catch { /* storage unavailable */ }

export const getLang = () => lang;
export const isRtl = () => lang === "ur";

/** Switches in place: screens listen for "munshi:lang" and redraw, keeping the route (no restart). */
export function setLang(next) {
  lang = next === "ur" ? "ur" : "en";
  try { localStorage.setItem(KEY, lang); } catch { /* ignore */ }
  applyLang();
  window.dispatchEvent(new CustomEvent("munshi:lang", { detail: lang }));
}

export function applyLang() {
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ur" ? "rtl" : "ltr";
}

export function t(text, vars) {
  let out = (lang === "ur" && UR[text]) || text;
  if (vars) for (const [k, v] of Object.entries(vars)) out = out.replaceAll(`{${k}}`, v);
  return out;
}

export const speechLang = () => (lang === "ur" ? "ur-PK" : "en-IN");

applyLang();
