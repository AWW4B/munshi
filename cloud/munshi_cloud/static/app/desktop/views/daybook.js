// Day Book: one day's money in against money out, and (for today) what needs the owner's attention.
// Replaces the old Today page. The sentence is written by code from the day's rows; the Spine draws the same figures to scale.
import { h, icon, go, toast } from "/common/lib.js";
import { t, getLang, speechLang } from "/common/i18n.js";
import { canListen, listen } from "/common/voice.js";
import { dateText, weekdayText, isoDate, moneyText } from "/common/format.js";
import { money, fig, spine, say, stamp, stateBlock, phrase } from "/common/visual.js";
import { loadInto, partialNote, sectionHead } from "../ui.js";
import { dataTable } from "../table.js";

const KIND_LABEL = { sale: "Sale", payment_received: "Payment received", purchase: "Purchase", expense: "Expense", payment_made: "Payment made" };

function shiftDay(iso, days) {
  const d = new Date(`${iso}T00:00:00`);
  d.setDate(d.getDate() + days);
  return isoDate(d);
}

export default async function daybook(page, route, ctx) {
  const { data } = ctx;
  const today = isoDate();
  const day = /^\d{4}-\d{2}-\d{2}$/.test(route.query.date ?? "") && route.query.date <= today ? route.query.date : today;
  const isToday = day === today;
  const lang = getLang();

  const dayNav = h("div", { class: "day-nav", role: "group", "aria-label": t("Choose a day") },
    h("button", { class: "btn btn-secondary btn-icon btn-sm", type: "button", "aria-label": t("Previous day"), onclick: () => go(`daybook?date=${shiftDay(day, -1)}`) }, icon("chevron-left", 18)),
    h("input", { class: "input day-pick", type: "date", value: day, max: today, "aria-label": t("Day"), onchange: (e) => e.target.value && go(`daybook?date=${e.target.value}`) }),
    h("button", { class: "btn btn-secondary btn-icon btn-sm", type: "button", "aria-label": t("Next day"), disabled: isToday, onclick: () => go(`daybook?date=${shiftDay(day, 1)}`) }, icon("chevron-right", 18)),
    !isToday && h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: () => go("daybook") }, t("Today")));

  const bookHost = h("section", { class: "section first" });
  const attentionHost = h("section", { class: "section" });
  page.replaceChildren(
    h("header", { class: "page-head" },
      h("div", null, h("h1", null, isToday ? t("Today") : weekdayText(day, lang)), h("p", null, `${weekdayText(day, lang)} · `, dateText(day, lang, { withYear: true }))),
      h("div", { class: "page-actions" }, dayNav)),
    isToday && askBar(),
    bookHost,
    isToday && attentionHost);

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
          action: ctx.canWrite && h("button", { class: "btn btn-primary", type: "button", onclick: async () => (await import("../entry.js")).openEntry(ctx) }, icon("plus", 18), t("New sale, payment or expense")) }));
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
    return h("div", { class: "stack-lg" }, partialNote(d.pos),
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
