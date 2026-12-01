import { formatCell, formatDateTime, formatDay } from "../../lib/format";

/** A list value as a person reads it: dates day first, with how far off they are. */
export function showValue(field, value) {
  if (!value || !["date", "datetime"].includes(field.ftype)) return formatCell(value);
  if (field.ftype === "datetime") return formatDateTime(value);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const days = Math.round((new Date(`${String(value).slice(0, 10)}T00:00:00`) - today) / 864e5);
  const when = days === 0 ? "today" : days === 1 ? "tomorrow" : days === -1 ? "yesterday"
    : days > 0 ? `in ${days} days` : `${-days} days ago`;
  return Number.isNaN(days) ? formatCell(value) : `${formatDay(value, true)} · ${when}`;
}
