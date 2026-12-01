/** Presentation helpers shared across pages. */

/**
 * Format a number as a currency string using shop settings: "Rs. 4,800", "− Rs. 420".
 * @param {number|string} value
 * @param {{currency?: string, currency_position?: string}} settings
 */
export function formatMoney(value, settings) {
  const currency = settings?.currency ?? "";
  const amount = Math.round((Number(value) || 0) * 100) / 100;
  const formatted = Math.abs(amount).toLocaleString("en-US", { maximumFractionDigits: 2 });
  const position = settings?.currency_position ?? settings?.currencyPosition;
  const text = position === "after" ? `${formatted} ${currency}`.trim() : `${currency} ${formatted}`.trim();
  return amount < 0 ? `− ${text}` : text;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-12-01…" → "1 Dec 2026" (day first everywhere); short drops the current year. */
export function formatDay(value, short = false) {
  const found = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(value ?? ""));
  if (!found) return String(value ?? "");
  const [, year, month, day] = found;
  const text = `${Number(day)} ${MONTHS[month - 1]}`;
  return short && Number(year) === new Date().getFullYear() ? text : `${text} ${year}`;
}

/** "2026-12-01 20:54" → "8:54 pm" */
export function formatTime(value) {
  const found = /[T ](\d\d):(\d\d)/.exec(String(value ?? ""));
  if (!found) return "";
  const hour = Number(found[1]);
  return `${hour % 12 || 12}:${found[2]} ${hour < 12 ? "am" : "pm"}`;
}

/** "2026-11-21T16:03:25" → "21 Nov 2026, 4:03 pm" */
export function formatDateTime(value) {
  if (!value) return "";
  const time = formatTime(value);
  return time ? `${formatDay(value)}, ${time}` : formatDay(value);
}

/** YYYY-MM-DD on this computer's clock (toISOString would give the UTC day). */
export function localDay(date = new Date()) {
  const two = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
}

/** The day n days before today, as YYYY-MM-DD. */
export function daysAgo(n) {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return localDay(d);
}

/** What a person typed, day first: "1/12/2026", "1-12", "1 Dec 2026" → "2026-12-01", or "" if it is not a date. */
export function parseDay(text, today = new Date()) {
  const found = /^\s*(\d{1,2})[\s./-]+(\d{1,2}|[a-z]{3,})(?:[\s./,-]+(\d{2}|\d{4}))?\s*$/i.exec(text);
  if (!found) return "";
  const [, day, monthText, yearText] = found;
  const month = /\d/.test(monthText) ? Number(monthText)
    : MONTHS.findIndex((m) => monthText.toLowerCase().startsWith(m.toLowerCase())) + 1;
  const year = !yearText ? today.getFullYear() : Number(yearText) + (yearText.length === 2 ? 2000 : 0);
  const date = new Date(year, month - 1, Number(day));
  return date.getMonth() === month - 1 && date.getDate() === Number(day) ? localDay(date) : "";
}

/** "1 bill", "2 bills" */
export const count = (n, one, many = `${one}s`) =>
  `${Number(n || 0).toLocaleString("en-US")} ${Number(n) === 1 ? one : many}`;

/** Human label for an arbitrary cell value. */
export function formatCell(value) {
  if (value === null || value === undefined) return "";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) return value.join(", ");
  return String(value);
}
