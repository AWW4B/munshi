// The rules for Munshi working the app on screen, with no page code in them so they can be tested on their own.
// The security list and the yes/no words are mirrored on the server (agent_actions.py, assistant.py); tests keep them equal.

// Security-related controls: Munshi opens the page and points at them, the owner presses them. One regular expression per entry.
export const SECURITY_WORDS = [
  "\\bpin\\b", "password", "passcode", "\\binvit", "\\bteam\\b", "\\broles?\\b", "\\bmembers?\\b", "\\bphones?\\b", "\\bpair", "quick login", "link code", "qr code",
  "link a shop computer", "shop computer link", "delete (all )?(my )?(data|account)", "delete everything", "delete for good", "\\bbackups?\\b", "back up",
  "restore (a |from |the )?backup", "recovery", "download everything", "database", "\\bpos (source|connection|mapping)", "\\bmapping\\b", "\\bconnect",
  "permissions?", "tables the ai", "approval limit", "credit limit", "change limit", "set a limit", "\\bapprove\\b", "\\breject\\b", "\\bdeny\\b",
  "log ?out", "sign ?out", "unlink", "disconnect"
];
// Pages where every control is security-related.
export const SECURITY_PAGES = ["settings/team", "data"];

const SECURITY_RE = new RegExp(SECURITY_WORDS.map((w) => `(?:${w})`).join("|"), "i");

export const norm = (s) => String(s ?? "").replace(/\s+/g, " ").trim().toLowerCase();

/** English text of a control that is security-related (a screen in Urdu is checked against SECURITY_LABELS, translated, by the caller). */
export function isSecurityText(text) {
  const own = norm(text);
  return Boolean(own) && SECURITY_RE.test(own);
}

/** Concrete English labels of the security controls in the app, compared (translated) with what an element shows. */
export const SECURITY_LABELS = [
  "Change PIN", "Set a PIN", "Owner PIN", "Invite", "Generate link code", "Show QR code", "New code", "Delete all my data", "Delete everything", "Delete for good",
  "Back up now", "Download a backup", "Download everything", "Approve", "Reject", "Deny", "Log out", "Set a limit", "Change limit", "Approval limit",
  "Remove", "Pause", "Link a shop computer", "Keep my data"
];

/** The address (without the leading #/) is one of the security pages. */
export function routeIsSecurity(route) {
  const base = String(route || "").replace(/^#?\/?/, "").split("?")[0];
  return SECURITY_PAGES.some((p) => base === p || base.startsWith(`${p}/`));
}

/** A step the assistant may only point at: it names a security control, or it is on a security page. */
export function mustGuide(step, route) {
  if (step.op === "guide") return true;
  if (step.op === "go" || step.op === "open") return false;
  return isSecurityText(step.target) || routeIsSecurity(route);
}

/** 2 = the visible text is the label, 1 = it contains it, 0 = no match. `wanted` is the English label and its translation. */
export function matchTier(text, wanted) {
  const have = norm(text);
  if (!have) return 0;
  const options = wanted.map(norm).filter(Boolean);
  if (options.includes(have)) return 2;
  return options.some((w) => have.includes(w)) ? 1 : 0;
}

/** The nth match (1-based; -1 or "last" = the last; 0 or missing = the first) of a list. */
export function nthOf(list, nth) {
  if (!list.length) return null;
  const n = nth === "last" ? -1 : Number(nth) || 0;
  return n < 0 ? list[list.length + n] ?? null : list[Math.max(0, n - 1)] ?? null;
}

const WESTERN = { "٠": 0, "١": 1, "٢": 2, "٣": 3, "٤": 4, "٥": 5, "٦": 6, "٧": 7, "٨": 8, "٩": 9, "۰": 0, "۱": 1, "۲": 2, "۳": 3, "۴": 4, "۵": 5, "۶": 6, "۷": 7, "۸": 8, "۹": 9 };
export const westernDigits = (s) => String(s ?? "").replace(/[٠-٩۰-۹]/g, (d) => String(WESTERN[d]));

/** "add 10 to what is in the field": 40 + 10 = "50". Returns "" when the field's text is not a number. */
export function addToNumber(current, delta) {
  const base = Number(westernDigits(current).replace(/[,\s]/g, ""));
  const add = Number(westernDigits(delta).replace(/[,\s]/g, ""));
  if (!Number.isFinite(base) || !Number.isFinite(add) || String(current ?? "").trim() === "") return "";
  const sum = Math.round((base + add) * 1000) / 1000;
  return String(sum);
}

/** Pause between keystrokes: visible but quick, about a second at most for one field; none when the owner prefers reduced motion. */
export function typingDelay(length, reduced = false) {
  if (reduced || length <= 0) return 0;
  return Math.max(8, Math.min(90, Math.floor(1000 / length)));
}

const YES = new Set(["yes", "yeah", "yep", "yup", "ok", "okay", "haan", "han", "haa", "ha", "ji", "jee", "theek", "thik", "bilkul", "sahi", "zaroor", "karo", "kardo", "kar", "do", "ہاں", "جی",
  "ٹھیک", "بالکل", "صحیح", "ضرور", "کرو", "کریں", "کر", "دو", "hai", "ہے", "g", "please", "dein", "den"]);
const YES_WEAK = new Set(["hai", "ہے", "g", "please", "dein", "den", "do", "دو", "kar", "کر"]);
const NO = new Set(["no", "nope", "nahi", "nahin", "nai", "na", "cancel", "ruko", "stop", "change", "badlo", "badlein", "badlen", "tabdeel", "نہیں", "نہ", "نہی", "روکو", "منسوخ", "تبدیل", "بدلیں",
  "mat", "مت", "ji", "جی"]);
const NO_WEAK = new Set(["mat", "مت", "ji", "جی"]);

/** "yes" or "no" when the whole sentence is only a yes or a no (English, Roman Urdu, Urdu), else null. Same words as the server. */
export function polarity(text) {
  const words = String(text ?? "").toLowerCase().split(/[\s.,!?؟،۔:;-]+/).filter(Boolean);
  if (!words.length || words.length > 4) return null;
  if (words.every((w) => YES.has(w)) && words.some((w) => !YES_WEAK.has(w))) return "yes";
  if (words.every((w) => NO.has(w)) && words.some((w) => !NO_WEAK.has(w))) return "no";
  return null;
}

/** Steps written the old way ({go}, {click}, {type, into}) as the new ones ({op, ...}). */
export function normalizeStep(step) {
  if (step.op) return step;
  if (step.go) return { op: "go", page: step.go };
  if (step.click !== undefined) return { op: "click", target: step.click, optional: step.optional };
  if (step.type !== undefined) return { op: "type", target: step.into, value: String(step.type) };
  return step;
}

/** Where the question can be answered from: what the owner asked about the screen needs a snapshot; nothing else does. */
export const asksAboutScreen = (text) =>
  /\b(numbers?|graphs?|charts?|figures|screen|page|bars?|table)\b|گراف|نمبر|اسکرین|چارٹ|صفحہ/i.test(text)
  && /\b(kya|matlab|mean|means|meaning|show|shows|explain|samjh\w*|samajh\w*|batao|bataiye|what|describe|read)\b|کیا|مطلب|سمجھ|بتا/i.test(text);
