// Overview: today's questions, usage against each plan, what each customer costs to serve, and AI quality.
import { h, head, section, kpis, load, table, st, pct, num } from "/admin/console.js";
import { barChart } from "/admin/charts.js";

const money = (v, currency) => (currency === "USD" ? `$${v.toFixed(2)}` : `Rs ${Math.round(v).toLocaleString()}`);

export default async function overview(page, route, ctx) {
  const body = h("div", { class: "cx-body" });
  page.append(head("Overview", "How Munshi is doing today."), body);
  await load(body, async () => {
    const [o, usage, billing, quality] = await Promise.all([ctx.api.get("/api/admin/overview"), ctx.api.get("/api/admin/usage"), ctx.api.get("/api/admin/billing"), ctx.api.get("/api/admin/quality")]);
    return { o, usage, billing, quality };
  }, ({ o, usage, billing, quality }) => {
    const day = (i) => new Date(Date.now() - (6 - i) * 86400000).toLocaleDateString(undefined, { weekday: "short" });
    const cost = new Map(billing.costPerTenant.map((c) => [c.name, c]));
    return h("div", { class: "cx-body" },
      kpis([{ label: "Questions today", value: num(o.questionsToday) }, { label: "Failed today", value: num(o.failedToday), bad: o.failedToday > 0 }, { label: "Reply time, p95", value: `${o.p95Seconds} s` },
        { label: "Confirmations rejected, 7 days", value: pct(o.confirmRejectRate) }]),
      h("div", { class: "chart-card" }, h("h3", null, "Questions, last 7 days"), barChart({ label: "Questions per day", height: 150, bars: o.series.map((value, i) => ({ label: day(i), value })) })),
      section("Usage this month", table([{ label: "Customer", key: "name" }, { label: "Plan", key: "plan" },
        { label: "Questions", render: (u) => [h("progress", { class: "bar", max: Math.max(1, u.monthly_query_quota), value: u.queries, "aria-label": "Share of the monthly quota used" }), `${num(u.queries)} of ${num(u.monthly_query_quota)}`] },
        { label: "Failed", num: true, render: (u) => num(u.failed) }, { label: "AI-planned", num: true, render: (u) => num(u.llm_queries) }, { label: "Cost", num: true, render: (u) => money(cost.get(u.name)?.cost ?? 0, billing.currency) },
        { label: "Plan price", num: true, render: (u) => (cost.get(u.name)?.price ? `Rs ${num(cost.get(u.name).price)}` : "Free pilot") }], usage, { empty: "No customers yet. Add one under Shops." }), billing.note || null),
      section("AI quality", h("div", { class: "cx-stack" }, table([{ label: "Measure", key: "label" }, { label: "Now", num: true, key: "value" }, { label: "Target", key: "target" }, { label: "", render: (m) => st(m.ok ? "On target" : "Below target", m.ok ? "ok" : "bad") }], quality.metrics),
        table([{ label: "Planner model", render: () => quality.versions.planner }, { label: "Catalogue", render: () => quality.versions.catalogue }, { label: "Prompt", render: () => quality.versions.prompt }, { label: "Speech", render: () => quality.versions.asr }], [{}]))));
  });
}
