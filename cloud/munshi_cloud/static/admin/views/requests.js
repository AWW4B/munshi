// AI requests: one row per question the assistant handled. Shows how it was answered, never what was asked or answered.
import { h, ago, emptyState, seg, fmtNumber } from "/common/lib.js";
import { pageHead, loadInto } from "/app/desktop/ui.js";

const STATUS = {
  ok: "Answered", chat: "Small talk", draft: "Entry drafted", confirm: "Asked to confirm", clarify: "Asked to rephrase", unsupported: "Not supported",
  quota: "Over the monthly limit", rejected: "Query rejected", error: "Error", offline: "Shop computer offline",
};
const PROBLEM = new Set(["rejected", "error", "offline"]);

export default async function requests(page, route, ctx) {
  const body = h("div");
  page.replaceChildren(pageHead({ title: "AI requests", subtitle: "Every question the assistant handled: how it was answered, how long it took and what failed. What people asked is not shown here." }), body);
  let filter = "problems";
  const paint = () => loadInto(body, ctx, () => ctx.data.requests(filter), ({ requests: rows }) => {
    const tabs = seg([{ id: "problems", label: "Problems only" }, { id: "all", label: "All requests" }], filter, (id) => { filter = id; paint(); }).el;
    const table = rows.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
      h("thead", null, h("tr", null, ["When", "Customer", "Result", "Model", "Tokens in / out", "Time", "Error"].map((c) => h("th", null, c)))),
      h("tbody", null, rows.map((r) => h("tr", null,
        h("td", { class: "muted nowrap", title: new Date(r.created_at * 1000).toLocaleString() }, ago(r.created_at)),
        h("td", { class: "cell-main" }, r.tenant),
        h("td", null, h("span", { class: `tag${PROBLEM.has(r.status) ? " tag-alert" : ""}` }, STATUS[r.status] ?? r.status)),
        h("td", { class: "muted" }, r.model ? `${r.model}` : (r.route === "catalogue" ? "built-in rule" : "-")),
        h("td", { class: "num" }, r.model ? `${fmtNumber(r.input_tokens ?? 0)} / ${fmtNumber(r.output_tokens ?? 0)}` : "-"),
        h("td", { class: "num" }, r.total_ms != null ? `${fmtNumber(r.total_ms)} ms` : "-"),
        h("td", { class: "muted" }, r.error || "")))))) : emptyState({ icon: "list", title: filter === "problems" ? "No problems" : "No requests yet", body: filter === "problems" ? "Every recent request was answered or asked for more." : "Requests appear here as people ask." });
    return h("div", { class: "stack" }, tabs, table);
  });
  await paint();
}
