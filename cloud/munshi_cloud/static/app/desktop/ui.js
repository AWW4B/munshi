// Desktop-only building blocks: page header, loading with honest states, section heads, shared buttons.
import { h, icon, skeleton, toast, openDialog, field, setBusy, initials, fmtMoney, moneyEl, fmtDate } from "/common/lib.js";
import { t } from "/common/i18n.js";
import { actionErrorText, friendlyError } from "/common/answer.js";
import { stateBlock, stamp, measure, measureKey } from "/common/visual.js";
import { niceMax } from "/common/scale.js";

export function pageHead({ title, subtitle, actions }) {
  return h("header", { class: "page-head" },
    h("div", null, h("h1", null, title), subtitle && h("p", null, subtitle)),
    actions && h("div", { class: "page-actions" }, actions));
}

/** The honest state for a failed read: what happened, what still works, what to do next. Never sample data. */
export function errorBlock(error, { onRetry, what } = {}) {
  const retry = onRetry && h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: onRetry }, icon("refresh", 16), t("Try again"));
  if (error?.status === 503 || error?.status === 502 || error?.status === 504) {
    return stateBlock({ kind: "offline", body: what ?? t("These figures come from your POS through the shop computer. Entries you record in Munshi are still saved."), action: retry });
  }
  if (error?.status === 403) return stateBlock({ kind: "forbidden", body: t("Ask the shop owner if you need this.") });
  if (error?.status === 501) return stateBlock({ kind: "setup", body: error.message || t("This part of Munshi is not switched on for your shop yet.") });
  const info = friendlyError(error ?? {});
  return stateBlock({ kind: "error", title: info.title, body: info.body, action: info.retry ? retry : null });
}

/** Loads into a host: a skeleton, then the render, or an honest state with a retry. */
export async function loadInto(host, ctx, load, render, { lines = 5, what } = {}) {
  const token = Symbol();
  host._token = token;
  host.replaceChildren(skeleton(lines));
  try {
    const result = await load();
    if (host._token !== token) return;
    host.replaceChildren(render(result));
  } catch (error) {
    if (host._token !== token) return;
    if (error?.status === 401) return;
    host.replaceChildren(errorBlock(error, { what, onRetry: () => loadInto(host, ctx, load, render, { lines, what }) }));
  }
}

/** When the POS could not be read but Munshi's own rows still came back: say so above them. */
export function partialNote(pos) {
  if (!pos || pos.state === "ok") return null;
  return h("div", { class: "note tone-alert", role: "status" }, icon("alert", 16),
    h("p", null, pos.state === "offline"
      ? t("Your shop computer is offline, so this shows only what was recorded in Munshi. POS sales are missing until it is back.")
      : t("The POS could not be read just now, so this shows only what was recorded in Munshi.")));
}

export function sectionHead(title, { action, sub } = {}) {
  return h("div", { class: "section-head" }, h("div", null, h("h2", null, title), sub && h("p", { class: "section-sub" }, sub)), action);
}

export const mono = (name, tone) => h("span", { class: `mono-tile${tone ? " " + tone : ""}`, "aria-hidden": "true" }, initials(name));

/** A server status word as a Stamp (glyph plus word). */
export const statusTag = (status) => stamp(status);

/** A customer's debt by age on a shared scale: recent outline, 31 to 60 days hatched, over 60 days solid. */
export function ageMeasure({ a, b, c }, { scale, limit, compact = false } = {}) {
  const total = a + b + c;
  const end = scale ?? niceMax(Math.max(total, limit ?? 0));
  const label = t("{total} owed: {a} from the last 30 days, {b} from 31 to 60 days, {c} over 60 days.", { total: fmtMoney(total), a: fmtMoney(a), b: fmtMoney(b), c: fmtMoney(c) })
    + (limit ? " " + t("Credit limit {limit}.", { limit: fmtMoney(limit) }) : "");
  return measure({
    parts: [{ key: "a", value: a, pattern: "outline", tone: "owed" }, { key: "b", value: b, pattern: "hatch", tone: "owed" }, { key: "c", value: c, pattern: "solid", tone: "owed" }],
    scale: end, notch: limit ? { value: limit, label: t("Limit") } : null, label, compact,
  });
}

export function ageKey({ a, b, c }) {
  return measureKey([
    { pattern: "outline", tone: "owed", label: t("0 to 30 days"), value: a },
    { pattern: "hatch", tone: "owed", label: t("31 to 60 days"), value: b },
    { pattern: "solid", tone: "owed", label: t("Over 60 days"), value: c },
  ]);
}

export function mutationToast(result, doneMessage) {
  toast(result.preview ? t("Demo: nothing was saved.") : doneMessage);
}

export function actionButton(label, iconName, onClick, { variant = "secondary", small = false } = {}) {
  const btn = h("button", { class: `btn btn-${variant}${small ? " btn-sm" : ""}`, type: "button" }, iconName && icon(iconName, small ? 16 : 18), label);
  btn.addEventListener("click", async () => {
    setBusy(btn, true);
    try { await onClick(btn); } catch (error) { toast(actionErrorText(error), { tone: "error" }); } finally { setBusy(btn, false); }
  });
  return btn;
}

export { h, icon, field, openDialog, fmtMoney, moneyEl, fmtDate };
