// Reports: how the shop is doing, as sentences written from the figures, each with its drawing and its rows.
// This month is compared with the same days of last month, never with all of it.
import { h, icon, seg, toCsv, downloadText, go } from "/common/lib.js";
import { t, getLang, speechLang } from "/common/i18n.js";
import { canSpeak, speak } from "/common/voice.js";
import { dateText, weekdayText, moneyText, numberText, percentChange, shortAmount, isoDate } from "/common/format.js";
import { niceMax } from "/common/scale.js";
import { money, fig, say, measure, stateBlock, stamp, phrase } from "/common/visual.js";
import { pageHead, loadInto, sectionHead, ageMeasure, ageKey } from "../ui.js";
import { dataTable } from "../table.js";

/** The middle half of the days (25th to 75th percentile): what a usual day looks like. */
export function usualBand(values) {
  const sorted = [...values].sort((a, b) => a - b);
  if (sorted.length < 4) return null;
  const at = (p) => { const i = (sorted.length - 1) * p; const lo = Math.floor(i); return sorted[lo] + (sorted[Math.ceil(i)] - sorted[lo]) * (i - lo); };
  return { low: at(0.25), high: at(0.75) };
}

export default async function reports(page, route, ctx) {
  const { data } = ctx;
  const lang = getLang();
  const period = route.query.period === "last" ? "last" : "this";
  const body = h("div");
  let current = null;

  const periodSeg = seg([{ id: "this", label: t("This month") }, { id: "last", label: t("Last month") }], period, (id) => go(`reports?period=${id}`));
  page.replaceChildren(pageHead({ title: t("Reports"), subtitle: t("How the shop is doing, in words first and figures second."), actions: [periodSeg.el,
    h("button", { class: "btn btn-secondary", type: "button", onclick: () => current && downloadText("munshi-best-sellers.csv", toCsv([t("Product"), t("Sales"), t("Quantity")], current.topProducts.map((p) => [p.name, p.value, p.quantity]))) }, icon("download", 18), t("Download"))] }), body);

  await loadInto(body, ctx, () => data.reports(period), ({ data: r }) => {
    current = r;
    return h("div", null,
      h("section", { class: "section first" }, salesSection(r)),
      h("section", { class: "section" }, dailySection(r.daily)),
      h("section", { class: "section" }, sellersSection(r.topProducts)),
      h("section", { class: "section" }, owedSection()),
      r.insights.length > 0 && h("section", { class: "section" }, sectionHead(t("Worth a look")),
        h("ul", { class: "attention" }, r.insights.map((i) => h("li", null, h("button", { class: "attention-row", type: "button", onclick: () => go(i.route) },
          stamp(i.tone === "owe" ? "over-limit" : i.id === "expiring-week" ? "expiring" : i.id === "low-stock" ? "reorder" : i.tone === "ok" ? "paid" : "due", { quiet: true }),
          h("span", { class: "grow" }, h("b", null, t(i.title)), lang === "en" && h("span", { class: "muted insight-body" }, i.body)), icon("chevron-right", 18)))))),
      r.slow.length > 0 && h("section", { class: "section" }, sectionHead(t("Slow movers"), { sub: t("On the shelf, but not sold for 30 days or more.") }),
        dataTable({ caption: t("Slow movers"), rows: r.slow, rowKey: (s) => s.name, sort: { key: "days", dir: "desc" }, columns: [
          { key: "name", label: t("Product"), sort: (s) => s.name.toLowerCase(), cell: (s) => h("span", { class: "cell-main", dir: "auto" }, s.name) },
          { key: "days", label: t("Not sold for"), num: true, sort: (s) => s.days, cell: (s) => h("span", { class: "figure" }, s.days >= 365 ? t("a year or more") : t("{n} days", { n: s.days })) },
          { key: "qty", label: t("On the shelf"), num: true, sort: (s) => s.quantity, cell: (s) => h("span", { class: "figure" }, `${numberText(s.quantity)} ${s.unit}`) },
        ] }).el));
  }, { what: t("Reports are read from your POS through the shop computer.") });

  function explainButton(topic, text) {
    const out = h("p", { class: "explanation", hidden: true });
    const btn = h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: async () => {
      const res = await data.explain(topic, text);
      out.textContent = res.data.text;
      out.hidden = false;
      if (canSpeak) speak(res.data.text, speechLang());
    } }, icon("speaker", 16), t("Say it simply"));
    return { btn, out };
  }

  function salesSection(r) {
    const s = r.sales;
    const change = percentChange(s.current, s.sameDaysPrevious);
    const sentence = period === "last"
      ? phrase("Last month you sold {amount} from {n} sales. {credit} of it was on credit.", { amount: money(s.current), n: fig(s.count), credit: money(s.credit) })
      : h("span", null, phrase("In the first {days} days of this month you sold {amount}.", { days: fig(s.daysSoFar), amount: money(s.current) }), " ",
        s.sameDaysPrevious ? (change >= 0 ? phrase("That is {pct}% more than the same days last month ({then}).", { pct: fig(Math.abs(change)), then: money(s.sameDaysPrevious) })
          : phrase("That is {pct}% less than the same days last month ({then}).", { pct: fig(Math.abs(change)), then: money(s.sameDaysPrevious) }))
          : t("There is nothing from the same days last month to compare with."));
    const scale = niceMax(Math.max(s.current, s.sameDaysPrevious ?? 0));
    const visual = period === "this" && s.sameDaysPrevious != null ? h("div", { class: "compare" },
      h("div", { class: "compare-row" }, h("span", null, t("This month, days 1 to {n}", { n: s.daysSoFar })), measure({ parts: [{ key: "now", value: s.current, pattern: "solid", tone: "in" }], scale, label: t("This month so far: {amount}", { amount: moneyText(s.current) }) }), money(s.current)),
      h("div", { class: "compare-row" }, h("span", null, t("Last month, days 1 to {n}", { n: s.daysSoFar })), measure({ parts: [{ key: "then", value: s.sameDaysPrevious, pattern: "outline", tone: "in" }], scale, label: t("Same days last month: {amount}", { amount: moneyText(s.sameDaysPrevious) }) }), money(s.sameDaysPrevious)),
      s.previous != null && h("p", { class: "hint" }, phrase("All of last month came to {amount}.", { amount: money(s.previous) }))) : null;
    const ex = explainButton("sales", sentence.cloneNode(true).textContent);
    return h("div", { class: "stack" }, sectionHead(t("Sales"), { action: ex.btn }), say({ sentence, visual }), ex.out,
      h("p", { class: "muted" }, phrase("{n} sales, {credit} on credit", { n: fig(s.count), credit: money(s.credit) })));
  }

  function dailySection(daily) {
    if (!daily.length) return stateBlock({ kind: "empty", title: t("No daily sales yet") });
    const today = isoDate();
    const finished = daily.filter((d) => d.date !== today);
    const band = usualBand(finished.map((d) => d.value));
    const scale = niceMax(Math.max(1, ...daily.map((d) => d.value)));
    const slow = band ? finished.filter((d) => d.value < band.low) : [];
    const sentence = band
      ? h("span", null, phrase("A usual day brings in between {low} and {high}.", { low: money(Math.round(band.low)), high: money(Math.round(band.high)) }), " ",
        slow.length ? phrase("Slower than usual: {days}.", { days: h("span", null, slow.map((d, i) => [i ? (lang === "ur" ? "، " : ", ") : "", h("bdi", null, `${weekdayText(d.date, lang)} ${dateText(d.date, lang)}`)])) }) : t("No day was slower than usual."))
      : t("A few more days of sales are needed to say what a usual day looks like.");
    const pct = (v) => `${Math.min(100, (v / scale) * 100)}%`;
    const chart = h("div", { class: "days", role: "img", "aria-label": t("Sales for each of the last 14 days. The shaded band is a usual day.") },
      h("div", { class: "days-axis", "aria-hidden": "true" }, h("bdi", { dir: "ltr" }, shortAmount(scale, lang)), h("bdi", { dir: "ltr" }, "0")),
      h("div", { class: "days-plot" },
        band && (() => { const b = h("span", { class: "days-band", "aria-hidden": "true" }); b.style.bottom = pct(band.low); b.style.height = `calc(${pct(band.high)} - ${pct(band.low)})`; return b; })(),
        daily.map((d) => {
          const isToday = d.date === today;
          const low = band && !isToday && d.value < band.low;
          const bar = h("span", { class: `day-bar${isToday ? " is-today" : ""}${low ? " is-low" : ""}` });
          bar.style.height = d.value ? `max(2px, ${pct(d.value)})` : "0";
          return h("div", { class: "day", title: `${dateText(d.date, lang)}: ${moneyText(d.value)}` }, bar,
            h("small", { "aria-hidden": "true" }, h("bdi", { dir: "ltr" }, String(new Date(`${d.date}T00:00:00`).getDate()))), low ? icon("arrow-down", 12) : null);
        })));
    const records = () => dataTable({ caption: t("Sales by day"), rows: daily, rowKey: (d) => d.date, sort: { key: "date", dir: "desc" }, columns: [
      { key: "date", label: t("Day"), sort: (d) => d.date, cell: (d) => `${weekdayText(d.date, lang)} ${dateText(d.date, lang)}` },
      { key: "value", label: t("Sales"), num: true, sort: (d) => d.value, cell: (d) => money(d.value) },
      { key: "usual", label: t("Compared with a usual day"), cell: (d) => (!band || d.date === today ? h("span", { class: "faint" }, d.date === today ? t("Today, still open") : "-") : d.value < band.low ? t("Slower") : d.value > band.high ? t("Busier") : t("Usual")) },
    ] }).el;
    return h("div", { class: "stack" }, sectionHead(t("The last 14 days")), say({ sentence, visual: h("div", { class: "stack" }, chart,
      h("p", { class: "hint" }, t("Shaded band: a usual day (the middle half of these days). Today is outlined because it is not over yet."))), records: { count: daily.length, render: records } }));
  }

  function sellersSection(top) {
    if (!top.length) return h("div", null, sectionHead(t("Best sellers")), stateBlock({ kind: "empty", compact: true, title: t("No sales yet this month") }));
    const scale = niceMax(top[0].value);
    const ex = explainButton("products", `${top[0].name} ${moneyText(top[0].value)}`);
    return h("div", { class: "stack" }, sectionHead(t("Best sellers"), { action: ex.btn }),
      say({ sentence: phrase("{name} is your best seller, at {amount}.", { name: top[0].name, amount: money(top[0].value) }) }), ex.out,
      h("div", { class: "ranked" }, top.map((p) => h("div", { class: "ranked-row" },
        h("span", { class: "ranked-name", dir: "auto", title: p.name }, p.name),
        measure({ parts: [{ key: "v", value: p.value, pattern: "solid", tone: "in" }], scale, compact: true, label: `${p.name}: ${moneyText(p.value)}` }),
        money(p.value), h("small", { class: "faint figure" }, `${numberText(p.quantity)}`)))),
      h("p", { class: "scale-note" }, h("span", { class: "scale-caption" }, t("Same scale for every product"), h("bdi", { dir: "ltr" }, `0 – ${shortAmount(scale, lang)}`))));
  }

  function owedSection() {
    const host = h("div", { class: "stack" });
    loadInto(host, ctx, () => data.customers(), ({ data: c }) => {
      const sum = (k) => c.list.reduce((a, x) => a + Math.max(0, x[k] ?? 0), 0);
      const parts = { a: sum("due_0_30"), b: sum("due_31_60"), c: sum("due_over_60") };
      const total = parts.a + parts.b + parts.c;
      if (!total) return stateBlock({ kind: "empty", compact: true, title: t("Nobody owes you anything right now") });
      return say({ sentence: h("span", null, phrase("Customers owe you {total}.", { total: money(total) }), " ", parts.c ? phrase("{amount} of it is over 60 days old.", { amount: money(parts.c) }) : t("None of it is over 60 days old.")),
        visual: h("div", { class: "stack" }, ageMeasure(parts, { scale: niceMax(total) }), ageKey(parts), h("button", { class: "link-btn", type: "button", onclick: () => go("customers") }, t("See who owes you"))) });
    }, { lines: 2 });
    return h("div", { class: "stack" }, sectionHead(t("Money your customers owe")), host);
  }
}
