// Reports: a few plain-language sections instead of a wall of charts. Each can be read aloud.
import { h, icon, seg, fmtMoney, moneyEl, fmtNumber, fmtDate, previewTag, toCsv, downloadText, go } from "/common/lib.js";
import { t, speechLang } from "/common/i18n.js";
import { canSpeak, speak } from "/common/voice.js";
import { pageHead, loadInto, sectionHead, ageBar, ageLegend } from "../ui.js";

export default async function reports(page, route, ctx) {
  const { data } = ctx;
  const period = route.query.period === "last" ? "last" : "this";
  const body = h("div");
  let current = null;

  const periodSeg = seg([{ id: "this", label: t("This month") }, { id: "last", label: t("Last month") }], period, (id) => go(`reports?period=${id}`));
  page.replaceChildren(pageHead({ title: t("Reports"), subtitle: t("How the shop is doing, in words first and numbers second."), actions: [periodSeg.el,
    h("button", { class: "btn btn-secondary", type: "button", onclick: () => current && downloadText("munshi-best-sellers.csv", toCsv([t("Product"), t("Sales"), t("Quantity")], current.topProducts.map((p) => [p.name, p.value, p.quantity]))) }, icon("download", 18), t("Download"))] }), body);

  await loadInto(body, ctx, () => data.reports(period), (r) => {
    current = r;
    const delta = r.sales.previous ? (r.sales.current - r.sales.previous) / r.sales.previous : null;
    const salesText = delta === null
      ? t("{amount} in sales from {n} sales, {credit} of it on credit.", { amount: fmtMoney(r.sales.current), n: r.sales.count, credit: fmtMoney(r.sales.credit) })
      : t("Sales are {amount}, {pct}% {dir} than last month, from {n} sales.", { amount: fmtMoney(r.sales.current), pct: Math.abs(Math.round(delta * 100)), dir: delta >= 0 ? t("higher") : t("lower"), n: r.sales.count });
    const top = r.topProducts[0];
    const productsText = top ? t("{name} is your best seller at {value}.", { name: top.name, value: fmtMoney(top.value) }) : t("No sales yet this period.");

    const explainer = (topic, text) => {
      const out = h("div", { class: "explanation", hidden: true });
      const btn = h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: async () => {
        const res = await data.explain(topic, text);
        out.replaceChildren(icon("info", 16), h("p", null, res.data.text), res.preview && previewTag());
        out.hidden = false;
        if (canSpeak) speak(res.data.text, speechLang());
      } }, icon("speaker", 16), t("Explain this"));
      return { btn, out };
    };
    const salesEx = explainer("sales", salesText);
    const prodEx = explainer("products", productsText);

    const max = Math.max(...r.extras.daily.map((d) => d.value), 1);
    const daily = h("div", { class: "bars", role: "img", "aria-label": t("Sales for the last 14 days") }, r.extras.daily.map((d, i) => {
      const bar = h("span", { class: `bar${i === r.extras.daily.length - 1 ? " is-last" : ""}`, title: `${fmtDate(d.date)}: ${fmtMoney(d.value)}` });
      bar.style.height = `${Math.max(4, Math.round((d.value / max) * 116))}px`;
      return h("div", null, bar, h("small", { class: "num" }, new Date(d.date + "T00:00:00").getDate()));
    }));
    const maxP = Math.max(...r.topProducts.map((p) => p.value), 1);

    const owedHost = h("div", { class: "stack" }, h("span", { class: "sk sk-w-60" }));
    data.customers().then((c) => {
      const sum = (k) => c.data.list.reduce((a, x) => a + x[k], 0);
      const parts = { a: sum("due_0_30"), b: sum("due_31_60"), c: sum("due_over_60") };
      owedHost.replaceChildren(h("div", { class: "stat-value" }, moneyEl(parts.a + parts.b + parts.c)), ageBar(parts), ageLegend(parts), h("button", { class: "link-btn", type: "button", onclick: () => go("customers") }, t("See who owes you"), " →"));
    }).catch(() => owedHost.replaceChildren(h("p", { class: "muted" }, t("Could not load this right now."))));

    return h("div", null,
      h("section", { class: "section first" }, sectionHead(t("Sales"), { action: salesEx.btn }),
        h("div", { class: "report-lead" }, h("div", { class: "stat-value" }, moneyEl(r.sales.current)), delta !== null && h("span", { class: `delta ${delta >= 0 ? "delta-up" : "delta-down"}` }, `${delta >= 0 ? "+" : "-"}${Math.abs(Math.round(delta * 100))}% ${t("vs last month")}`)),
        h("p", { class: "muted" }, t("{n} sales, {credit} on credit", { n: r.sales.count, credit: fmtMoney(r.sales.credit) })), salesEx.out,
        h("div", { class: "chart-block" }, h("h3", null, t("Last 14 days"), " ", r.extras.preview && previewTag()), daily)),

      h("section", { class: "section" }, sectionHead(t("Best sellers"), { action: prodEx.btn }), prodEx.out,
        h("div", { class: "hbars" }, r.topProducts.map((p) => { const m = h("div", { class: "meter" }, h("span")); m.firstChild.style.transform = `scaleX(${Math.max(0.02, p.value / maxP)})`; return h("div", { class: "hbar" }, h("span", { class: "hbar-name", dir: "auto" }, p.name), m, h("span", { class: "num hbar-val" }, fmtMoney(p.value))); }))),

      h("section", { class: "section" }, sectionHead(t("Money your customers owe")), owedHost),

      h("section", { class: "section" }, sectionHead(t("Worth a look"), { preview: r.extras.preview }),
        h("ul", { class: "list insights" }, r.extras.insights.map((i) => h("li", null, h("i", { class: `dot dot-${i.tone === "ok" ? "ok" : i.tone}` }), h("div", { class: "grow" }, h("div", { class: "list-title" }, t(i.title)), h("div", { class: "list-sub" }, t(i.body))), h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: () => go(i.route) }, t("Open"), icon("chevron-right", 14)))))),

      h("section", { class: "section" }, sectionHead(t("Slow movers"), { preview: r.extras.preview }),
        h("ul", { class: "list" }, r.extras.slow.map((s) => h("li", null, h("div", { class: "grow" }, h("div", { class: "list-title", dir: "auto" }, s.name), h("div", { class: "list-sub" }, t("Not sold for {n} days", { n: s.days }))), h("span", { class: "num muted" }, `${fmtNumber(s.quantity)} ${s.unit} ${t("on the shelf")}`))))));
  });
}
