// Turning an answer's rows into display text and spoken text. Every figure comes from the result rows.
import { fmtMoney, fmtNumber, fmtDate } from "/common/lib.js";
import { t } from "/common/i18n.js";
import { onShopPc } from "/common/shopstate.js";

export const label = (column) => t(column.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase()));

export function cellText(value, type) {
  if (value === null || value === undefined) return "-";
  if (typeof value === "boolean") return value ? t("Yes") : t("No");
  if (typeof value === "number") return type === "pkr" ? fmtMoney(value) : fmtNumber(value);
  if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value)) return fmtDate(value);
  return String(value);
}

/** Text a person would say: the summary, plus the first few rows when the list is short. */
export function spokenText(msg) {
  const parts = [msg.answer];
  const rows = msg.rows ?? [];
  if (rows.length > 1 && rows.length <= 5 && typeof rows[0][0] === "string") {
    for (const row of rows.slice(0, 3)) {
      const money = row.findIndex((v, i) => typeof v === "number" && msg.column_types?.[i] === "pkr");
      parts.push(money >= 0 ? `${row[0]}, ${fmtMoney(row[money])}` : String(row[0]));
    }
  }
  return parts.join(". ");
}

export const isEntryDraft = (msg) => msg.kind === "draft";

/**
 * What to tell the owner when an action (not a question) fails. The server's own sentence is used whenever it gave a specific
 * reason (wrong PIN, reminder limit, file too large...). Connection and server problems get the app's translated wording.
 */
export function actionErrorText(error) {
  const specific = [400, 403, 404, 409, 413, 415, 422, 423, 429];
  if (specific.includes(error?.status) && error.message) return error.message;
  const info = friendlyError(error ?? {});
  return `${info.title}. ${info.body}`;
}

export function friendlyError(error) {
  switch (error.status) {
    case 0: return { title: t("No internet connection"), body: t("Check your connection and try again."), retry: true };
    case 402: return { title: t("Question limit reached"), body: t("Your plan's monthly questions are used up. Ask the Munshi team to raise it."), retry: false };
    case 429: return { title: t("Slow down a little"), body: t("Wait a minute and ask again."), retry: true };
    case 503: return onShopPc()
      ? { title: t("Your POS is not connected"), body: t("Connect it in Settings, under Shop data & POS, to ask about sales and stock."), retry: false, offline: true }
      : { title: t("Your shop computer is offline"), body: t("Make sure it is switched on and connected to the internet."), retry: true, offline: true };
    case 502: case 504: return { title: t("The shop computer did not answer"), body: t("Please try again in a moment."), retry: true, offline: true };
    default: return { title: t("Something went wrong"), body: error.message, retry: true };
  }
}
