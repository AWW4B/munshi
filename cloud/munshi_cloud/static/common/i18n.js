// Interface language. English is the source: t("Some English text") returns the Urdu entry when one exists
// and the English text otherwise, so a missing translation never breaks a screen.

const KEY = "munshi.lang";
let lang = "en";
try { lang = localStorage.getItem(KEY) || (navigator.language?.startsWith("ur") ? "ur" : "en"); } catch { /* storage unavailable */ }

// The Urdu text is 95 KB and most screens never need it, so it is fetched only when the language is Urdu. A page that starts in Urdu waits
// for it (await langReady) before drawing; switching to Urdu redraws once it has arrived.
let UR = {};
let loading = null;
const loadUrdu = () => (loading ??= import("/common/strings-ur.js").then((module) => { UR = module.UR; }).catch(() => { /* English text shows instead */ }));
export const langReady = lang === "ur" ? loadUrdu() : Promise.resolve();

export const getLang = () => lang;

/** Switches in place: screens listen for "munshi:lang" and redraw, keeping the route (no restart). */
export function setLang(next) {
  lang = next === "ur" ? "ur" : "en";
  try { localStorage.setItem(KEY, lang); } catch { /* ignore */ }
  applyLang();
  const announce = () => window.dispatchEvent(new CustomEvent("munshi:lang", { detail: lang }));
  if (lang === "ur") loadUrdu().then(announce); else announce();
}

function applyLang() {
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ur" ? "rtl" : "ltr";
}

export function t(text, vars) {
  let out = (lang === "ur" && UR[text]) || text;
  if (vars) for (const [k, v] of Object.entries(vars)) out = out.replaceAll(`{${k}}`, v);
  return out;
}

const VOICES = { ur: "ur-PK", en: "en-IN", pa: "pa-PK", ps: "ps-AF" };
/** The voice for reading something aloud: the reply's own language when known (a Roman Urdu answer is Urdu, even in the English app), else the app's. */
export const speechLang = (language) => VOICES[language] || (lang === "ur" ? "ur-PK" : "en-IN");

applyLang();
