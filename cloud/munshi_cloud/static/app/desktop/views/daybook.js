// Today: one page, three tabs. Day is one day's money in against money out (and, for today, what needs the owner's attention);
// This month and Last month are the sales report. Sentences are written by code from the figures; drawings use the same figures to scale.
import { h, icon, go, toast, seg, toCsv, downloadText, may } from "/common/lib.js";
import { t, getLang, speechLang } from "/common/i18n.js";
import { dateText, weekdayText, isoDate, moneyText, numberText, percentChange, shortAmount } from "/common/format.js";
import { niceMax } from "/common/scale.js";
import { canListen, canSpeak, listen, speak } from "/common/voice.js";
import { money, fig, spine, say, stamp, stateBlock, phrase, measure } from "/common/visual.js";
import { pageHead, actionButton, loadInto, partialNote, sectionHead, ageMeasure, ageKey } from "../ui.js";
import { dataTable } from "../table.js";

const KIND_LABEL = { sale: "Sale", payment_received: "Payment received", purchase: "Purchase", expense: "Expense", payment_made: "Payment made" };

function shiftDay(iso, days) {
  const d = new Date(`${iso}T00:00:00`);
  d.setDate(d.getDate() + days);
  return isoDate(d);
}

/** The middle half of the days (25th to 75th percentile): what a usual day looks like. */
function usualBand(values) {
  const sorted = [...values].sort((a, b) => a - b);
  if (sorted.length < 4) return null;
  const at = (p) => { const i = (sorted.length - 1) * p; const lo = Math.floor(i); return sorted[lo] + (sorted[Math.ceil(i)] - sorted[lo]) * (i - lo); };
  return { low: at(0.25), high: at(0.75) };
}

const kpis = (items) => h("div", { class: "kpis" }, items.map(([label, value, sub]) => h("div", { class: "kpi" }, h("span", { class: "kpi-label" }, label), h("b", { class: "kpi-value" }, value), sub && h("span", { class: "kpi-sub" }, sub))));
const newEntry = (ctx) => ctx.canWrite && h("button", { class: "btn btn-primary", type: "button", onclick: async () => (await import("../entry.js")).openEntry(ctx) }, icon("plus", 18), t("New sale, payment or expense"));

export default async function today(page, route, ctx) {
  const { data } = ctx;
  const lang = getLang();
  const now = isoDate();
  const reports = may(ctx.me, "reports.view");
  const tab = !reports ? "day" : route.segments[0] === "reports" ? (route.query.period === "last" ? "last" : "this") : ["this", "last"].includes(route.query.tab) ? route.query.tab : "day";
  const day = tab === "day" && /^\d{4}-\d{2}-\d{2}$/.test(route.query.date ?? "") && route.query.date <= now ? route.query.date : now;
  const isToday = day === now;
  const tabs = seg([{ id: "day", label: t("Day") }, { id: "this", label: t("This month") }, { id: "last", label: t("Last month") }], tab, (id) => go(id === "day" ? "daybook" : `daybook?tab=${id}`));

  const dayNav = tab === "day" && h("div", { class: "day-nav", role: "group", "aria-label": t("Choose a day") },
    h("button", { class: "btn btn-secondary btn-icon btn-sm", type: "button", "aria-label": t("Previous day"), onclick: () => go(`daybook?date=${shiftDay(day, -1)}`) }, icon("chevron-left", 18)),
    h("input", { class: "input day-pick", type: "date", value: day, max: now, "aria-label": t("Day"), onchange: (e) => e.target.value && go(`daybook?date=${e.target.value}`) }),
    h("button", { class: "btn btn-secondary btn-icon btn-sm", type: "button", "aria-label": t("Next day"), disabled: isToday, onclick: () => go(`daybook?date=${shiftDay(day, 1)}`) }, icon("chevron-right", 18)),
    !isToday && h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: () => go("daybook") }, t("Today")));

  const bookHost = h("section", { class: "section first" });
  const attentionHost = h("section", { class: "section" });
  const title = tab === "this" ? t("This month") : tab === "last" ? t("Last month") : isToday ? t("Today") : weekdayText(day, lang);
  page.replaceChildren(
    pageHead({ title, subtitle: tab === "day" ? `${weekdayText(day, lang)} · ${dateText(day, lang, { withYear: true })}` : null, actions: [reports && tabs.el, dayNav] }),
    tab === "day" && isToday && askBar(),
    bookHost,
    tab === "day" && isToday && attentionHost);

  if (tab !== "day") { await loadInto(bookHost, ctx, () => data.reports(tab), ({ data: r }) => month(r, tab), { lines: 6 }); return; }
  const loads = [loadInto(bookHost, ctx, () => data.daybook(day), ({ data: d }) => book(d), { lines: 6 })];
  if (isToday) loads.push(loadInto(attentionHost, ctx, () => data.today(), ({ data: d }) => attention(d), { lines: 3 }));
  await Promise.all(loads);

  /* ---------- The day's money ---------- */
  function book(d) {
    const T = d.totals;
    const rows = [
      { label: t("Sales"), sub: T.salesOnCredit ? t("{amount} of it on credit", { amount: moneyText(T.salesOnCredit) }) : null, in: T.sales, out: 0 },
      { label: t("Payments received"), in: T.paymentsIn, out: 0 },
      { label: t("Purchases"), in: 0, out: T.purchases },
      { label: t("Expenses"), in: 0, out: T.expenses },
      { label: t("Payments made"), in: 0, out: T.paymentsOut },
    ];
    const all = [...d.in.map((r) => ({ ...r, side: "in" })), ...d.out.map((r) => ({ ...r, side: "out" }))];
    if (!all.length) {
      return h("div", { class: "stack" }, partialNote(d.pos),
        stateBlock({ kind: "empty", title: isToday ? t("Nothing recorded yet today") : t("Nothing was recorded on this day"),
          body: isToday ? t("Sales from your POS and entries you record in Munshi appear here as they happen.") : t("Pick another day, or record a missed entry."),
          action: newEntry(ctx) }));
    }
    const net = T.in - T.out;
    const sentence = h("span", null,
      isToday ? phrase("Today {in} came in and {out} went out.", { in: money(T.in), out: money(T.out) })
        : phrase("On {day}, {in} came in and {out} went out.", { day: dateText(day, lang), in: money(T.in), out: money(T.out) }), " ",
      T.salesOnCredit ? h("span", null, phrase("{amount} of the sales is on credit, so it is not in the drawer.", { amount: money(T.salesOnCredit) }), " ") : null,
      net >= 0 ? phrase("More came in than went out, by {amount}.", { amount: money(net) }) : phrase("More went out than came in, by {amount}.", { amount: money(-net) }));
    const records = () => dataTable({
      caption: t("Every entry on this day"),
      rows: all, rowKey: (r) => r.id,
      sort: { key: "amount", dir: "desc" },
      columns: [
        { key: "kind", label: t("What"), sort: (r) => t(KIND_LABEL[r.kind]), cell: (r) => h("span", { class: `kind-mark tone-${r.side === "in" ? "in" : "out"}` }, icon(r.side === "in" ? "arrow-down" : "upload", 14), t(KIND_LABEL[r.kind] ?? r.kind)) },
        { key: "party", label: t("Who or what for"), sort: (r) => r.party || r.note, cell: (r) => h("div", null, h("div", { class: "cell-main clamp-2", dir: "auto", title: r.party || r.note || null }, r.party || r.note || "-"), h("div", { class: "cell-sub" }, r.ref)) },
        { key: "credit", label: t("On credit"), num: true, sort: (r) => r.onCredit, cell: (r) => (r.onCredit ? money(r.onCredit) : h("span", { class: "faint" }, "-")) },
        { key: "amount", label: t("Amount"), num: true, sort: (r) => (r.side === "in" ? r.amount : -r.amount), cell: (r) => money(r.side === "in" ? r.amount : -r.amount, { signed: true }) },
        { key: "via", label: t("From"), sort: (r) => r.via, cell: (r) => h("span", { class: "via" }, icon(r.via === "pos" ? "monitor" : "edit", 14), r.via === "pos" ? t("POS") : t("Munshi")) },
      ],
      totals: { kind: all.length === 1 ? t("1 entry") : t("{n} entries", { n: all.length }), amount: money(net, { signed: true }) },
    }).el;
    return h("div", { class: "stack-lg" }, partialNote(d.pos), d.ownOnly && h("p", { class: "hint" }, t("Only the entries you recorded are shown.")),
      kpis([[t("Came in"), money(T.in)], [t("Went out"), money(T.out)], [t("Left over"), money(net, { signed: true })], [t("Sales on credit"), money(T.salesOnCredit)]]),
      say({ sentence, visual: spine({ rows, caption: t("Money in and out on this day") }), records: { count: all.length, render: records } }));
  }

  /* ---------- What needs attention (today only) ---------- */
  function attention(d) {
    const items = [];
    const approvals = d.approvals.items.length;
    if (approvals) items.push({ stamp: "waiting", text: approvals === 1 ? t("1 entry is waiting for approval.") : t("{n} entries are waiting for approval.", { n: approvals }), route: "money/approvals" });
    for (const c of d.customers.filter((c) => c.over_limit).sort((a, b) => b.owed - a.owed).slice(0, 3)) {
      items.push({ stamp: "over-limit", text: phrase("{name} owes {owed}, over their limit of {limit}.", { name: c.name, owed: money(c.owed), limit: money(c.credit_limit) }), route: `customers/${encodeURIComponent(c.id)}` });
    }
    for (const c of d.customers.filter((c) => c.due_over_60 > 0 && !c.over_limit).sort((a, b) => b.due_over_60 - a.due_over_60).slice(0, 3)) {
      items.push({ stamp: "due", text: phrase("{name} has owed {amount} for more than 60 days.", { name: c.name, amount: money(c.due_over_60) }), route: `customers/${encodeURIComponent(c.id)}` });
    }
    if (d.lowStock?.count) items.push({ stamp: "reorder", text: d.lowStock.count === 1 ? t("1 product is at its reorder level.") : phrase("{n} products are at their reorder level.", { n: fig(d.lowStock.count) }), route: "stock" });
    if (d.expiring?.count) items.push({ stamp: "expiring", text: d.expiring.count === 1 ? t("1 batch expires within 30 days.") : phrase("{n} batches expire within 30 days.", { n: fig(d.expiring.count) }), route: "stock?tab=expiring" });
    const steps = d.setup.steps;
    const left = steps.filter((s) => !s.done);
    return h("div", { class: "stack-lg" },
      sectionHead(t("Needs your attention")),
      items.length
        ? h("ul", { class: "attention" }, items.map((a) => h("li", null, h("button", { class: "attention-row", type: "button", onclick: () => go(a.route) }, stamp(a.stamp), h("span", { class: "grow" }, a.text), icon("chevron-right", 18)))))
        : h("p", { class: "muted" }, d.pos?.state === "ok" ? t("Nothing needs your attention right now.") : t("Nothing recorded in Munshi needs your attention.")),
      left.length > 0 && h("div", { class: "setup" },
        h("h3", null, t("Finish setting up"), " ", h("span", { class: "faint" }, t("{done} of {total} done", { done: steps.length - left.length, total: steps.length }))),
        h("ul", { class: "list" }, steps.map((s) => h("li", null,
          h("span", { class: `check ${s.done ? "done" : ""}`, "aria-hidden": "true" }, s.done && icon("check", 14)),
          h("span", { class: `grow ${s.done ? "muted" : ""}` }, t(s.label), s.done && h("span", { class: "sr-only" }, ` (${t("done")})`)),
          !s.done && h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => go(s.route) }, t("Set up"), icon("arrow-right", 14)))))));
  }

  /* ---------- This month and last month ---------- */
  function month(r, period) {
    const quiet = !r.sales.count && !r.topProducts.length && r.daily.every((x) => !x.value);
    if (quiet) {
      return h("div", { class: "stack" }, partialNote(r.pos),
        stateBlock({ kind: "empty", title: period === "this" ? t("No sales this month yet") : t("No sales last month"), body: t("Sales from your POS and entries you record in Munshi appear here."), action: newEntry(ctx) }));
    }
    return h("div", null, partialNote(r.pos),
      h("section", { class: "section first" }, salesSection(r, period)),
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
  }

  function explainButton(topic, text) {
    const out = h("p", { class: "explanation", hidden: true });
    const btn = actionButton(t("Say it simply"), "speaker", async () => {
      const res = await data.explain(topic, text);
      out.textContent = res.data.text;
      out.hidden = false;
      if (canSpeak) speak(res.data.text, speechLang());
    }, { variant: "quiet", small: true });
    return { btn, out };
  }

  function salesSection(r, period) {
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
    return h("div", { class: "stack" }, kpis([[t("Sales"), money(s.current)], [t("Number of sales"), fig(s.count)], [t("On credit"), money(s.credit)],
      ...(period === "this" && s.sameDaysPrevious ? [[t("Against last month"), `${change >= 0 ? "+" : "-"}${Math.abs(change)}%`]] : [])]),
    sectionHead(t("Sales"), { action: ex.btn }), say({ sentence, visual }), ex.out);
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
    return h("div", { class: "stack" }, sectionHead(t("Best sellers"), { action: h("span", { class: "row" }, ex.btn, h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: () => downloadText("munshi-best-sellers.csv", toCsv([t("Product"), t("Sales"), t("Quantity")], top.map((p) => [p.name, p.value, p.quantity]))) }, icon("download", 16), t("Download"))) }),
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

  /* ---------- Asking from the Day Book ---------- */
  function askBar() {
    const input = h("input", { class: "ask-input", type: "text", dir: "auto", maxlength: 500, autocomplete: "off", "aria-label": t("Ask about your shop"), placeholder: t("Ask about your shop, in Urdu or English") });
    const send = () => { const q = input.value.trim(); if (q) go(`ask?q=${encodeURIComponent(q)}`); };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });
    let session = null;
    const mic = canListen && h("button", { class: "btn btn-quiet btn-icon", type: "button", "aria-label": t("Speak"), onclick: () => {
      if (session) { session.stop(); return; }
      mic.classList.add("is-live");
      session = listen({ lang: speechLang(), onInterim: (x) => { input.value = x; }, onResult: (x) => { input.value = x; send(); }, onEnd: () => { session = null; mic.classList.remove("is-live"); },
        onError: (c) => { if (c === "not-allowed") toast(t("Allow the microphone to speak to Munshi. You can type instead."), { tone: "error" }); } });
    } }, icon("mic", 20));
    return h("div", { class: "ask-hero" }, icon("ask", 20), input, mic, h("button", { class: "btn btn-primary", type: "button", onclick: send }, t("Ask"), icon("arrow-right", 18)));
  }
}
