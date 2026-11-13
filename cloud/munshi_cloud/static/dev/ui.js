// Building blocks for the developer portal. Text only ever reaches the page through h()/textContent, never as markup.
import { h, icon, skeleton, errorState, fmtNumber, seg, go } from "/common/lib.js";

export const ms = (v) => (v == null ? "-" : v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${Math.round(v)} ms`);
export const pct = (v, digits = 1) => (v == null ? "-" : `${(v * 100).toFixed(digits)}%`);
export const usd = (v) => (v == null ? "-" : v === 0 ? "$0" : v < 1 ? `$${v.toFixed(4)}` : `$${v.toFixed(2)}`);
export const num = (v) => (v == null ? "-" : fmtNumber(v));
export const stamp = (t, seconds = true) => (t ? new Date(t * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", ...(seconds ? { second: "2-digit" } : {}) }) : "-");
export const shortId = (id) => (id ? id.replace(/^req_/, "").slice(0, 10) : "-");

export function head({ title, subtitle, tools }) {
  return h("header", { class: "dev-head" }, h("div", null, h("h1", null, title), subtitle && h("p", null, subtitle)), tools && h("div", { class: "dev-tools" }, tools));
}

export const section = (title, body, note) => h("section", { class: "dev-section" }, h("h2", null, title, note && h("span", { class: "hint" }, note)), body);
export const card = (title, body, right) => h("div", { class: "dev-card" }, h("h3", null, h("span", null, title), right && h("span", { class: "hint" }, right)), body);

export function kpis(items) {
  return h("div", { class: "dev-kpis" }, items.map(({ label, value, sub, tone }) => h("div", null, h("div", { class: "stat-label" }, label), h("div", { class: `stat-value${tone ? ` delta-${tone}` : ""}` }, value), sub && h("small", null, sub))));
}

/** Skeleton while loading, an error state with retry if it fails, then the real render. */
export async function load(host, fetcher, render) {
  host.replaceChildren(skeleton(4));
  try {
    const data = await fetcher();
    host.replaceChildren(render(data));
  } catch (error) {
    host.replaceChildren(errorState({ title: "Could not load this", body: error.message, onRetry: () => load(host, fetcher, render), actionLabel: "Try again" }));
  }
}

/** columns: [{ label, key, num, render(row), mono, wrap }]. */
export function table(columns, rows, { onRow, empty = "Nothing in this range." } = {}) {
  if (!rows.length) return h("p", { class: "dev-note" }, empty);
  return h("div", { class: "table-wrap" }, h("table", { class: "table" },
    h("thead", null, h("tr", null, columns.map((c) => h("th", { class: c.num ? "num" : "" }, c.label)))),
    h("tbody", null, rows.map((row) => h("tr", onRow ? { tabindex: 0, onclick: () => onRow(row), onkeydown: (e) => { if (e.key === "Enter") onRow(row); } } : null,
      columns.map((c) => h("td", { class: `${c.num ? "num " : ""}${c.mono ? "mono " : ""}${c.wrap ? "wrap" : ""}`.trim() }, c.render ? c.render(row) : row[c.key] ?? "-")))))));
}

export const statusTag = (status) => h("span", { class: `tag ${status === "ok" || status === "draft" ? "tag-ok" : status === "error" || status === "offline" ? "tag-owe" : status === "confirm" ? "tag-warn" : ""}` }, status);

/** The time range, kept in the route so a link keeps its range. */
export function rangeControl(ctx, route) {
  return seg([{ id: "1", label: "24 hours" }, { id: "7", label: "7 days" }, { id: "30", label: "30 days" }], String(ctx.days), (id) => { ctx.setDays(Number(id)); go(`${route.segments[0] ?? "overview"}`, { replace: true }); }).el;
}

export { h, icon };
