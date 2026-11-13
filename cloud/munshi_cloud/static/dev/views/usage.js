import { h, head, load, table, rangeControl, usd, num, ms, stamp } from "../ui.js";
import { shareBar, compact } from "../chart.js";
import { tabs, go } from "/common/lib.js";

const COST_NOTE = "Cost is an estimate from the price table in the server configuration. It is not a bill.";

export default async function usage(page, route, ctx) {
  const body = h("div");
  const view = ["users", "models", "components"].includes(route.segments[1]) ? route.segments[1] : "users";
  const bar = tabs([{ id: "users", label: "By user" }, { id: "models", label: "By model" }, { id: "components", label: "By component" }], view, (id) => go(`usage/${id}`));
  page.append(head({ title: "Usage and cost", subtitle: COST_NOTE, tools: rangeControl(ctx, route) }), bar.el, h("div", { class: "dev-section" }, body));
  await load(body, () => ctx.get(`/api/dev/usage/${view}`), ({ items }) => {
    const tokens = (r) => (r.input_tokens ?? 0) + (r.output_tokens ?? 0);
    if (view === "users") return table([
      { label: "User", mono: true, key: "user_id" }, { label: "Shop", key: "tenant" }, { label: "Requests", num: true, render: (r) => num(r.requests) },
      { label: "Input tokens", num: true, render: (r) => num(r.input_tokens) }, { label: "Output tokens", num: true, render: (r) => num(r.output_tokens) },
      { label: "Memory tokens", num: true, render: (r) => num(r.memory_tokens) }, { label: "Compaction tokens", num: true, render: (r) => num(r.compaction_tokens) },
      { label: "Errors", num: true, render: (r) => num(r.errors) }, { label: "Cost", num: true, render: (r) => usd(r.cost_usd) }, { label: "Last seen", render: (r) => stamp(r.last_seen, false) }], items);
    if (view === "models") return table([
      { label: "Provider", key: "provider" }, { label: "Model", mono: true, key: "model" }, { label: "Calls", num: true, render: (r) => num(r.calls) },
      { label: "Input tokens", num: true, render: (r) => num(r.input_tokens) }, { label: "Output tokens", num: true, render: (r) => num(r.output_tokens) },
      { label: "Avg latency", num: true, render: (r) => ms(r.avg_ms) }, { label: "Errors", num: true, render: (r) => num(r.errors) }, { label: "Retries", num: true, render: (r) => num(r.retries) }, { label: "Cost", num: true, render: (r) => usd(r.cost_usd) }], items);
    const parts = items.map((c) => ({ label: c.component, value: tokens(c) })).filter((p) => p.value > 0);
    return h("div", null, parts.length ? h("div", { class: "dev-card" }, shareBar(parts)) : null, h("div", { class: "dev-section" }, table([
      { label: "Component", key: "component" }, { label: "Calls", num: true, render: (r) => num(r.calls) }, { label: "Input tokens", num: true, render: (r) => num(r.input_tokens) },
      { label: "Output tokens", num: true, render: (r) => num(r.output_tokens) }, { label: "Audio/units", num: true, render: (r) => (r.units ? compact(r.units) : "-") },
      { label: "Avg latency", num: true, render: (r) => ms(r.avg_ms) }, { label: "Errors", num: true, render: (r) => num(r.errors) }, { label: "Cost", num: true, render: (r) => usd(r.cost_usd) }], items)));
  });
}
