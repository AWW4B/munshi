/** Presentation helpers shared across pages. */

/**
 * Format a number as a currency string using shop settings.
 * @param {number|string} value
 * @param {{currency?: string, currency_position?: string}} settings
 */
export function formatMoney(value, settings) {
  const currency = settings?.currency ?? "";
  const amount = Math.round((Number(value) || 0) * 100) / 100;
  const formatted = amount.toLocaleString(undefined, { maximumFractionDigits: 2 });
  const position = settings?.currency_position ?? settings?.currencyPosition;
  return position === "after"
    ? `${formatted} ${currency}`.trim()
    : `${currency} ${formatted}`.trim();
}

/** "2026-11-21T16:03:25" → "2026-11-21 16:03" */
export function formatDateTime(value) {
  if (!value) return "";
  return String(value).replace("T", " ").slice(0, 16);
}

/** YYYY-MM-DD on this computer's clock (toISOString would give the UTC day). */
export function localDay(date = new Date()) {
  const two = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
}

/** Human label for an arbitrary cell value. */
export function formatCell(value) {
  if (value === null || value === undefined) return "";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) return value.join(", ");
  return String(value);
}
