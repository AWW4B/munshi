// Desktop-only building blocks: page header, loading wrapper, preview notes, shared dialogs.
import { h, icon, skeleton, errorState, previewTag, toast, openDialog, field, setBusy, initials, fmtMoney, moneyEl, fmtDate } from "/common/lib.js";
import { t } from "/common/i18n.js";
import { actionErrorText, friendlyError } from "/common/answer.js";

export function pageHead({ title, subtitle, actions }) {
  return h("header", { class: "page-head" },
    h("div", null, h("h1", null, title), subtitle && h("p", null, subtitle)),
    actions && h("div", { class: "page-actions" }, actions));
}

/** Loads into a host with a skeleton, an error state (with retry and, when the shop is offline, sample data) and the real render. */
export async function loadInto(host, ctx, load, render, { lines = 5 } = {}) {
  const token = Symbol();
  host._token = token;
  host.replaceChildren(skeleton(lines));
  try {
    const result = await load();
    if (host._token !== token) return;
    host.replaceChildren(render(result));
  } catch (error) {
    if (host._token !== token) return;
    const info = friendlyError(error);
    host.replaceChildren(errorState({
      title: info.title, body: info.body, onRetry: () => loadInto(host, ctx, load, render, { lines }),
    }));
    if (info.offline) {
      host.firstElementChild.append(h("button", { class: "link-btn", type: "button", onclick: () => { ctx.data.setSample(true); ctx.restart(); } }, t("Explore with sample data instead")));
    }
  }
}

export function sectionHead(title, { preview, action } = {}) {
  return h("div", { class: "section-head" }, h("h2", null, title, preview && previewTag()), action);
}

export const mono = (name, tone) => h("span", { class: `mono-tile${tone ? " " + tone : ""}`, "aria-hidden": "true" }, initials(name));

export function previewBanner(text) {
  return h("div", { class: "banner" }, icon("info", 18), h("p", null, text ?? t("This part shows sample data until it is connected.")));
}

export function statusTag(status) {
  const map = { Paid: "tag-ok", Saved: "tag-ok", Delivered: "tag-ok", Read: "tag-ok", Approved: "tag-ok", Active: "tag-ok", "On credit": "tag-owe", "Part paid": "tag-warn", Scheduled: "tag-warn", Invited: "tag-warn", "In review": "tag-warn", "Not delivered": "tag-owe", Recorded: "" };
  return h("span", { class: `tag ${map[status] ?? ""}` }, t(status));
}

export function ageBar({ a, b, c }) {
  const total = a + b + c || 1;
  const bar = h("div", { class: "agebar", role: "img", "aria-label": `${fmtMoney(a)} ${t("recent")}, ${fmtMoney(b)} ${t("31 to 60 days")}, ${fmtMoney(c)} ${t("over 60 days")}` },
    h("span", { class: "a1" }), h("span", { class: "a2" }), h("span", { class: "a3" }));
  [a, b, c].forEach((v, i) => { bar.children[i].style.flexGrow = String(v / total * 100); bar.children[i].hidden = v === 0; });
  return bar;
}

export function ageLegend({ a, b, c }) {
  const item = (cls, label, v) => h("span", null, h("i", { class: `dot ${cls}` }), `${label} `, h("b", { class: "num" }, fmtMoney(v)));
  return h("div", { class: "legend" }, item("dot-ok", t("0 to 30 days"), a), item("dot-warn", t("31 to 60 days"), b), item("dot-owe", t("Over 60 days"), c));
}

export function meter(ratio, tone) {
  const el = h("div", { class: `meter ${tone ?? ""}`, role: "img", "aria-label": `${Math.round(ratio * 100)}%` }, h("span"));
  el.firstChild.style.transform = `scaleX(${Math.min(1, Math.max(0, ratio))})`;
  return el;
}

/** Resolves true/false, so sensitive actions can ask for a PIN first. */
export function mutationToast(result, doneMessage) {
  toast(result.preview ? `${t("Preview only")}: ${t("nothing was saved.")}` : doneMessage);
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
