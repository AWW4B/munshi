// Usage and billing: what each customer used, what it cost, and whether the plan covers it.
import { h, fmtNumber, fmtMoney } from "/common/lib.js";
import { pageHead, loadInto, sectionHead, meter } from "/app/desktop/ui.js";

export default async function usage(page, route, ctx) {
  const { data } = ctx;
  const body = h("div");
  page.replaceChildren(pageHead({ title: "Usage and billing", subtitle: "Questions this month, how often they worked, and what each customer costs to serve." }), body);
  await loadInto(body, ctx, async () => { const [u, b] = await Promise.all([data.usage(), data.billing()]); return { u, b }; }, ({ u, b }) => {
    const billing = b.data;
    const usd = billing.currency === "USD";   // costs are in dollars until MUNSHI_USD_PKR is set, so they are not compared with rupee prices
    return h("div", { class: "stack-lg" },
      h("section", null, sectionHead("Questions this month"),
        h("div", { class: "table-wrap" }, h("table", { class: "table" },
          h("thead", null, h("tr", null, h("th", null, "Customer"), h("th", null, "Plan"), h("th", null, "Questions used"), h("th", { class: "num" }, "Could not answer"), h("th", { class: "num" }, "AI-planned"), h("th", { class: "num" }, "Average reply"))),
          h("tbody", null, u.map((x) => { const ratio = x.monthly_query_quota ? x.queries / x.monthly_query_quota : 0;
            return h("tr", null, h("td", { class: "cell-main" }, x.name), h("td", null, x.plan), h("td", { class: "limit-cell" }, meter(ratio, ratio > 1 ? "owe" : ratio > 0.8 ? "warn" : ""), h("small", { class: "faint num" }, `${fmtNumber(x.queries)} of ${fmtNumber(x.monthly_query_quota)}`)), h("td", { class: "num" }, fmtNumber(x.failed ?? 0)), h("td", { class: "num" }, fmtNumber(x.llm_queries ?? 0)), h("td", { class: "num" }, x.avg_ms ? `${x.avg_ms} ms` : "-")); })))),
        h("p", { class: "hint" }, "Standard lookups run without AI and cost almost nothing. AI-planned lookups are the main cost driver.")),
      h("section", null, sectionHead("Cost against price", { preview: b.preview }),
        h("div", { class: "table-wrap" }, h("table", { class: "table" },
          h("thead", null, h("tr", null, h("th", null, "Customer"), h("th", { class: "num" }, "Cost this month"), h("th", { class: "num" }, "Plan price"), h("th", null, "Margin"))),
          h("tbody", null, billing.costPerTenant.map((c) => h("tr", null, h("td", { class: "cell-main" }, c.name), h("td", { class: "num" }, usd ? "$" + c.cost.toFixed(2) : fmtMoney(c.cost)), h("td", { class: "num" }, c.price ? fmtMoney(c.price) : "Free pilot"),
            h("td", null, usd ? h("span", { class: "tag" }, "Needs exchange rate") : h("span", { class: `tag ${c.price >= c.cost ? "tag-ok" : "tag-warn"}` }, c.price === 0 ? "Pilot" : c.price >= c.cost ? "Covered" : "Below cost"))))))),
        billing.note && h("p", { class: "hint" }, billing.note)),
      h("section", null, sectionHead("Plans", { preview: b.preview }),
        h("ul", { class: "list" }, billing.plans.map((p) => h("li", null, h("span", { class: "grow list-title" }, p.name), h("span", { class: "num muted" }, p.price ? `${fmtMoney(p.price)} a month` : "Free"))))));
  });
}
