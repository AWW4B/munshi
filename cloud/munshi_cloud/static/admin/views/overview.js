// Overview: the whole fleet in one glance, and only the things that need a person.
import { h, icon, go, fmtNumber, ago } from "/common/lib.js";
import { pageHead, loadInto, sectionHead, meter } from "/app/desktop/ui.js";

export default async function overview(page, route, ctx) {
  const { data } = ctx;
  const body = h("div");
  page.replaceChildren(pageHead({ title: "Overview", subtitle: "How every customer and shop computer is doing right now." }), body);

  await loadInto(body, ctx, async () => {
    const [tenants, agents, usage, extras] = await Promise.all([data.tenants(), data.agents(), data.usage(), data.overviewExtras()]);
    return { tenants: tenants.tenants, agents, usage, extras };
  }, ({ tenants, agents, usage, extras }) => {
    const online = agents.filter((a) => a.connected).length;
    const queries = usage.reduce((a, u) => a + (u.queries || 0), 0);
    const failed = usage.reduce((a, u) => a + (u.failed || 0), 0);
    const active = tenants.filter((t) => t.status === "active").length;
    const figure = (label, value, note, route) => h("button", { class: "stat-btn", type: "button", onclick: () => go(route) }, h("div", { class: "stat-label" }, label), h("div", { class: "stat-value" }, h("span", { class: "figure" }, value)), h("div", { class: "stat-note" }, note));

    const attention = [];
    for (const a of agents.filter((a) => !a.connected && a.status === "active")) attention.push({ icon: "monitor", text: `${a.shop_name} (${a.tenant_name}) is offline${a.last_seen ? `, last seen ${ago(a.last_seen)}` : ""}`, route: "agents" });
    for (const u of usage.filter((u) => u.monthly_query_quota && u.queries / u.monthly_query_quota >= 0.8)) attention.push({ icon: "alert", text: `${u.name} has used ${Math.round((u.queries / u.monthly_query_quota) * 100)}% of its monthly questions`, route: "usage" });
    for (const t of tenants.filter((t) => t.status === "suspended")) attention.push({ icon: "lock", text: `${t.name} is suspended`, route: "customers" });
    const top = [...usage].sort((a, b) => b.queries - a.queries).slice(0, 6);
    const maxQ = Math.max(...top.map((u) => u.queries), 1);

    return h("div", null,
      h("section", { class: "section first" }, h("div", { class: "figure-row" },
        figure("Shop computers online", `${online} of ${agents.length}`, agents.length - online ? `${agents.length - online} not connected` : "All connected", "agents"),
        figure("Active customers", fmtNumber(active), `${tenants.length - active} suspended`, "customers"),
        figure("Questions this month", fmtNumber(queries), "across all customers", "usage"),
        figure("Could not answer", queries ? `${Math.round((failed / queries) * 100)}%` : "0%", `${fmtNumber(failed)} of ${fmtNumber(queries)}`, "usage"))),
      h("section", { class: "section" }, sectionHead("Needs attention"),
        attention.length ? h("ul", { class: "list attention" }, attention.map((a) => h("li", null, h("button", { class: "attention-row", type: "button", onclick: () => go(a.route) }, h("span", { class: "attention-icon" }, icon(a.icon, 18)), h("span", { class: "grow" }, a.text), icon("chevron-right", 18))))) : h("p", { class: "muted" }, "Everything is running normally.")),
      h("section", { class: "section" }, sectionHead("Busiest customers this month"),
        top.length ? h("div", { class: "hbars" }, top.map((u) => h("div", { class: "hbar" }, h("span", { class: "hbar-name" }, u.name), meter(Math.max(0.02, u.queries / maxQ)), h("span", { class: "num hbar-val" }, fmtNumber(u.queries))))) : h("p", { class: "muted" }, "No questions yet this month.")),
      h("section", { class: "section" }, sectionHead("Service health today", { preview: extras.preview }),
        h("div", { class: "figure-row" },
          [["Questions today", fmtNumber(extras.data.questionsToday)], ["Reply time (p95)", `${extras.data.p95Seconds} s`], ["Failed today", fmtNumber(extras.data.failedToday)], ["Entries rejected", `${(extras.data.confirmRejectRate * 100).toFixed(1)}%`]].map(([l, v]) => h("div", null, h("div", { class: "stat-label" }, l), h("div", { class: "stat-value" }, h("span", { class: "figure" }, v)))))));
  });
}
