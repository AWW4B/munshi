import { h, head, section, load, table, rangeControl, num, stamp, shortId } from "../ui.js";
import { go } from "/common/lib.js";

export default async function errors(page, route, ctx) {
  const body = h("div");
  page.append(head({ title: "Errors", subtitle: "Failed model and speech calls, grouped by component and message.", tools: rangeControl(ctx, route) }), body);
  await load(body, () => ctx.get("/api/dev/errors"), (e) => h("div", null,
    section("Provider errors", table([
      { label: "Component", key: "component" }, { label: "Model", mono: true, render: (r) => `${r.provider}/${r.model}` }, { label: "Message", wrap: true, key: "message" }, { label: "Count", num: true, render: (r) => num(r.count) },
      { label: "First", render: (r) => stamp(r.first_seen, false) }, { label: "Last", render: (r) => stamp(r.last_seen, false) },
      { label: "Examples", render: (r) => (ctx.rank >= 1 ? r.sample_request_ids.map((id) => h("a", { class: "mono", href: `#/requests/${id}` }, `${shortId(id)} `)) : "") }], e.call_errors, { empty: "No provider errors in this range." })),
    section("Failed requests", table([{ label: "Status", key: "status" }, { label: "Error", wrap: true, render: (r) => r.error || "-" }, { label: "Requests", num: true, render: (r) => num(r.n) }], e.request_failures, { empty: "No failed requests in this range." }))));
}
