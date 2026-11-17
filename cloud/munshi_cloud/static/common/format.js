// Figures, quantities and dates, the same way on every screen. Pure functions with no DOM, so they run under node:test.
// Money uses lakh grouping (1,84,500) and Western digits in both languages. Short forms (lakh, hazaar) are for labels only:
// a figure the owner acts on is always written in full.

const URDU_DIGITS = /[۰-۹٠-٩]/g;

/** "۴۰۰" or "٤٠٠" typed on an Urdu keyboard becomes "400". */
export function toWesternDigits(text) {
  return String(text ?? "").replace(URDU_DIGITS, (d) => String((d.charCodeAt(0) - (d >= "۰" ? 0x06f0 : 0x0660))));
}

/** What the owner typed into an amount field, as a number; null when it is not a usable amount. */
export function parseAmount(text) {
  const clean = toWesternDigits(text).replace(/rs\.?|rupees?|روپے|[,\s٬،]/gi, "").replace("٫", ".");
  if (!/^\d+(\.\d+)?$/.test(clean)) return null;
  const value = Number(clean);
  return Number.isFinite(value) ? value : null;
}

const whole = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const paisa = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const plain = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
const MINUS = "−";

/** 184500 -> "1,84,500"; 12.5 -> "12.50"; -2000 -> "−2,000". Amounts of a crore or more drop the paisa. */
export function amountText(n) {
  if (n == null || Number.isNaN(Number(n))) return "-";
  const value = Number(n);
  const abs = Math.abs(value);
  const body = Number.isInteger(abs) || abs >= 1e7 ? whole.format(Math.round(abs)) : paisa.format(abs);
  return (value < 0 && body !== "0" ? MINUS : "") + body;
}

export function moneyText(n) {
  return n == null || Number.isNaN(Number(n)) ? "-" : `Rs ${amountText(n)}`;
}

/** A signed figure for money in and out: "+Rs 6,000", "−Rs 4,000". */
export function signedMoneyText(n) {
  if (n == null || Number.isNaN(Number(n))) return "-";
  const value = Number(n);
  return `${value > 0 ? "+" : value < 0 ? MINUS : ""}Rs ${amountText(Math.abs(value))}`;
}

const SHORT = {
  en: [[1e7, "crore"], [1e5, "lakh"], [1e3, "thousand"]],
  ur: [[1e7, "کروڑ"], [1e5, "لاکھ"], [1e3, "ہزار"]],
};

/** For scale labels and axis ends only: 1840000 -> "18.4 lakh" / "18.4 لاکھ". */
export function shortAmount(n, lang = "en") {
  const value = Math.abs(Number(n) || 0);
  for (const [size, word] of SHORT[lang === "ur" ? "ur" : "en"]) {
    if (value >= size) {
      const scaled = value / size;
      const digits = scaled >= 100 ? 0 : 1;
      return `${Number(n) < 0 ? MINUS : ""}${Number(scaled.toFixed(digits))} ${word}`;
    }
  }
  return amountText(n);
}

export function numberText(n) {
  return n == null || Number.isNaN(Number(n)) ? "-" : plain.format(Number(n));
}

/** 12, "carton" -> "12 carton". Units are the shop's own words and are not translated. */
export function quantityText(n, unit) {
  return `${numberText(n)}${unit ? ` ${unit}` : ""}`;
}

function asDate(value) {
  if (value instanceof Date) return value;
  if (typeof value === "number") return new Date(value * 1000);
  const text = String(value ?? "");
  return new Date(text.length <= 10 ? `${text}T00:00:00` : text);
}

/** "17 Nov" (this year) or "17 Nov 2025"; Urdu month names with Western digits in Urdu. */
export function dateText(value, lang = "en", { withYear = false, today = new Date() } = {}) {
  if (value == null || value === "") return "-";
  const d = asDate(value);
  if (Number.isNaN(d.getTime())) return String(value);
  const year = withYear || d.getFullYear() !== today.getFullYear();
  return d.toLocaleDateString(lang === "ur" ? "ur-PK-u-nu-latn" : "en-GB", { day: "numeric", month: "short", ...(year ? { year: "numeric" } : {}) });
}

export function weekdayText(value, lang = "en") {
  const d = asDate(value);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString(lang === "ur" ? "ur-PK-u-nu-latn" : "en-GB", { weekday: "long" });
}

export function timeText(value, lang = "en") {
  const d = asDate(value);
  return Number.isNaN(d.getTime()) ? "-" : d.toLocaleTimeString(lang === "ur" ? "ur-PK-u-nu-latn" : "en-GB", { hour: "numeric", minute: "2-digit", hour12: true });
}

/** Whole days from an ISO date to today (never negative); null for no date. */
export function daysSince(iso, today = new Date()) {
  if (!iso) return null;
  const start = asDate(iso);
  const base = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  return Math.max(0, Math.round((base - new Date(start.getFullYear(), start.getMonth(), start.getDate())) / 86_400_000));
}

/** ISO date (YYYY-MM-DD) in local time. */
export function isoDate(d = new Date()) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** The change from one figure to another, as a whole percentage; null when there is nothing to compare with. */
export function percentChange(current, previous) {
  if (!previous || !Number.isFinite(previous) || !Number.isFinite(current)) return null;
  return Math.round((current / previous - 1) * 100);
}

const SUFFIXES = new Set(["jr", "sr", "ii", "iii", "iv", "&", "and", "of", "pvt", "ltd", "limited", "private"]);
const scriptOf = (ch) => (/\p{Script=Arabic}/u.test(ch) ? "arabic" : /\p{Script=Latin}/u.test(ch) ? "latin" : "other");

/** Up to two initials for a name tile: letters only, skipping numbers, brackets and suffixes (Jr, III), and never mixing scripts. */
export function initialsOf(name = "") {
  const letters = String(name).split(/\s+/)
    .map((w) => w.replace(/[^\p{L}]+/gu, ""))
    .filter((w) => w && !SUFFIXES.has(w.toLowerCase()))
    .map((w) => w.match(/\p{L}/u)[0]);
  if (!letters.length) return "?";
  const first = letters[0];
  const last = letters.length > 1 ? letters[letters.length - 1] : "";
  return (first + (last && scriptOf(last) === scriptOf(first) ? last : "")).toUpperCase();
}
