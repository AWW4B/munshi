// Customers: who owes what and how old it is, drawn to one scale, with the detail beside the list.
// Actions that follow: remind on WhatsApp, record a payment, set a credit limit (owner, with PIN).
import { h, icon, go, tabs, field, moneyInput, openDialog, askPin, toCsv, downloadText, debounce, seg } from "/common/lib.js";
import { t, getLang } from "/common/i18n.js";
import { resultToast } from "/common/data.js";
import { dateText, moneyText, parseAmount } from "/common/format.js";
import { niceMax, customerStanding } from "/common/scale.js";
import { money, fig, say, stamp, spine, stateBlock, scaleCaption, phrase } from "/common/visual.js";
import { pageHead, loadInto, partialNote, sectionHead, mono, ageMeasure, ageKey, actionButton } from "../ui.js";
import { dataTable, densityToggle } from "../table.js";

const sumOf = (list, key) => list.reduce((a, c) => a + Math.max(0, c[key] ?? 0), 0);

export default async function customers(page, route, ctx) {
  const { data } = ctx;
  const lang = getLang();
  const panel = h("div", { class: "panel" });
  let list = [];

  const active = route.query.tab === "reminders" ? "reminders" : "customers";
  const tabBar = tabs([{ id: "customers", label: t("Customers") }, { id: "reminders", label: t("Reminders") }], active, (id) => go(id === "reminders" ? "customers?tab=reminders" : "customers"));
  page.replaceChildren(
    pageHead({ title: t("Customers"), subtitle: t("Who buys on credit, what they owe you, and for how long."), actions: [
      h("button", { class: "btn btn-secondary", type: "button", onclick: () => list.length && downloadText("munshi-customers.csv", toCsv([t("Customer"), t("Owes"), t("0 to 30 days"), t("31 to 60 days"), t("Over 60 days"), t("Credit limit")], list.map((c) => [c.name, c.owed, c.due_0_30, c.due_31_60, c.due_over_60, c.credit_limit ?? ""]))) }, icon("download", 18), t("Export")),
    ] }),
    tabBar.el, h("div", { class: "tab-panel" }, panel));

  if (active === "reminders") { await remindersPanel(); return; }

  const detail = h("aside", { class: "split-detail", "aria-label": t("Customer details") });
  const listHost = h("div", { class: "stack" });
  const split = h("div", { class: "split" }, listHost, detail);
  let table = null;
  let openId = route.segments[0] ? decodeURIComponent(route.segments[0]) : null;
  let openedByKey = false;      // opened with Enter: the panel appears at once, without a fade

  const onKey = (e) => { if (e.key === "Escape" && openId && !document.querySelector("dialog[open]")) closeDetail(); };
  document.addEventListener("keydown", onKey);

  await loadInto(panel, ctx, () => data.customers(), ({ data: d }) => {
    list = d.list;
    listHost.replaceChildren(...overview(d));
    return h("div", { class: "stack-lg" }, partialNote(d.pos), split);
  }, { lines: 6 });
  if (openId) showDetail(openId);
  return {
    cleanup: () => document.removeEventListener("keydown", onKey),
    // Opening and closing a customer changes only the address: the list stays as it is, scroll and all.
    onRoute(next) {
      if ((next.query.tab ?? "customers") !== "customers") return false;
      const id = next.segments[0] ? decodeURIComponent(next.segments[0]) : null;
      if (id) { openId = id; showDetail(id); } else hideDetail();
      return true;
    },
  };

  /* ---------- Overview and list ---------- */
  function overview(d) {
    const owing = list.filter((c) => c.owed > 0);
    if (!list.length) {
      return [stateBlock({ kind: "empty", title: t("No customers yet"),
        body: d.pos?.state === "ok" ? t("Customers appear here once a sale on credit is recorded in your POS or in Munshi.") : t("Customers appear here once you record a sale on credit or a payment in Munshi."),
        action: ctx.canWrite && h("button", { class: "btn btn-primary", type: "button", onclick: async () => (await import("../entry.js")).openEntry(ctx, { type: "sale" }) }, icon("plus", 18), t("Record a sale")) })];
    }
    const parts = { a: sumOf(list, "due_0_30"), b: sumOf(list, "due_31_60"), c: sumOf(list, "due_over_60") };
    const total = sumOf(list, "owed");
    const overLimit = list.filter((c) => c.over_limit);
    const sentence = h("span", null,
      owing.length === 1 ? phrase("1 customer owes you {total}.", { total: money(total) }) : phrase("{n} customers owe you {total}.", { n: fig(owing.length), total: money(total) }), " ",
      parts.c ? phrase("{amount} of it is over 60 days old.", { amount: money(parts.c) }) : t("None of it is over 60 days old."), " ",
      overLimit.length ? (overLimit.length === 1 ? t("1 customer is over their credit limit.") : phrase("{n} customers are over their credit limit.", { n: fig(overLimit.length) })) : null);
    const summary = say({ sentence, visual: h("div", { class: "stack" }, ageMeasure(parts, { scale: niceMax(total) }), ageKey(parts)) });

    const state = { q: "", filter: "owing" };
    const body = h("div");
    const search = h("input", { class: "input", type: "search", placeholder: t("Search customers"), "aria-label": t("Search customers") });
    const scale = niceMax(Math.max(1, ...list.map((c) => Math.max(c.owed, c.credit_limit ?? 0))));
    const filters = seg([
      { id: "owing", label: t("Owing") }, { id: "over60", label: t("Over 60 days") },
      ...(list.some((c) => c.over_limit) ? [{ id: "limit", label: t("Over limit") }] : []), { id: "all", label: t("Everyone") }], state.filter, (id) => { state.filter = id; paint(); });
    const density = h("span");
    const paint = () => {
      const rows = list.filter((c) => c.name.toLowerCase().includes(state.q)
        && (state.filter === "all" || (state.filter === "owing" && c.owed > 0) || (state.filter === "over60" && c.due_over_60 > 0) || (state.filter === "limit" && c.over_limit)));
      table = dataTable({
        caption: t("Customers and what they owe"),
        rows, rowKey: (c) => c.id, selected: openId,
        sort: { key: "owed", dir: "desc" },
        onOpen: (c, how) => { openedByKey = Boolean(how?.keyboard); go(`customers/${encodeURIComponent(c.id)}`); },
        empty: t("No customers match. Try a different name or filter."),
        columns: [
          { key: "name", label: t("Customer"), sort: (c) => c.name.toLowerCase(), cell: (c) => h("div", { class: "who" }, mono(c.name, c.due_over_60 > 0 ? "owed" : ""),
            h("div", null, h("div", { class: "cell-main", dir: "auto" }, c.name), h("div", { class: "cell-sub" }, c.last_sale_date ? `${t("Last sale")} ${dateText(c.last_sale_date, lang)}` : c.source === "munshi" ? t("Recorded in Munshi") : ""))) },
          { key: "owed", label: t("Owes"), num: true, sort: (c) => c.owed, cell: (c) => money(c.owed) },
          { key: "age", label: t("By age"), head: h("span", { class: "th-stack" }, t("By age"), scaleCaption(scale)), sort: (c) => c.due_over_60 * 1e6 + c.due_31_60, hideBelow: "lg",
            cell: (c) => (c.owed > 0 ? ageMeasure({ a: c.due_0_30, b: c.due_31_60, c: c.due_over_60 }, { scale, limit: c.credit_limit, compact: true }) : h("span", { class: "faint" }, "-")) },
          { key: "standing", label: t("Standing"), sort: (c) => ["over-limit", "due", "settled", "in-credit"].indexOf(customerStanding(c)), cell: (c) => stamp(customerStanding(c)) },
          { key: "limit", label: t("Limit"), num: true, sort: (c) => c.credit_limit, hideBelow: "md", cell: (c) => (c.credit_limit ? money(c.credit_limit) : h("span", { class: "faint" }, "-")) },
        ],
        totals: { name: t("{n} shown", { n: rows.length }), owed: money(rows.reduce((a, c) => a + c.owed, 0)) },
      });
      density.replaceChildren(densityToggle(table, rows.length > 30));
      if (rows.length > 30) table.setCompact(true);
      body.replaceChildren(table.el);
    };
    search.addEventListener("input", debounce(() => { state.q = search.value.trim().toLowerCase(); paint(); }, 120));
    paint();
    return [summary, h("div", { class: "toolbar" }, h("div", { class: "search-wrap" }, icon("search", 18), search), filters.el, density), body,
      h("p", { class: "hint" }, t("Each bar is drawn to the same scale. Outline is the last 30 days, hatched is 31 to 60 days, solid is over 60 days. The upright mark is the credit limit."))];
  }

  /* ---------- Detail beside the list ---------- */
  function hideDetail() {
    const was = openId;
    openId = null;
    detail.replaceChildren();
    split.classList.remove("is-open");
    table?.select(null);
    if (was) table?.focusRow(was);
  }

  function closeDetail() { go("customers"); }

  function showDetail(id) {
    const c = list.find((x) => x.id === id);
    if (openedByKey || split.classList.contains("is-open")) detail.dataset.instant = ""; else delete detail.dataset.instant;
    openedByKey = false;
    split.classList.add("is-open");
    table?.select(id);
    if (!c) {
      detail.replaceChildren(stateBlock({ kind: "empty", title: t("This customer is not in the list"), body: t("They may have been renamed in the POS."), action: h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: closeDetail }, t("Close")) }));
      return;
    }
    const standing = customerStanding(c);
    const ledgerHost = h("div");
    const limitLine = c.credit_limit
      ? (c.owed > c.credit_limit ? h("p", null, phrase("Over the limit of {limit} by {amount}.", { limit: money(c.credit_limit), amount: money(c.owed - c.credit_limit) }))
        : h("p", { class: "muted" }, phrase("{amount} left before the limit of {limit}.", { amount: money(c.credit_limit - Math.max(0, c.owed)), limit: money(c.credit_limit) })))
      : h("p", { class: "muted" }, t("No credit limit is set."));
    detail.replaceChildren(
      h("div", { class: "detail-head" },
        h("div", null, h("h2", { dir: "auto", tabindex: "-1", class: "detail-title" }, c.name), h("p", { class: "muted" }, c.phone ? h("bdi", { dir: "ltr" }, c.phone) : t("No phone number"))),
        h("button", { class: "btn btn-quiet btn-icon btn-sm", type: "button", "aria-label": t("Close"), title: "Esc", onclick: closeDetail }, icon("x", 18))),
      h("div", { class: "stack-lg" },
        h("div", { class: "detail-figure" }, h("span", { class: "muted" }, c.owed < 0 ? t("In credit") : t("Owes you")), h("div", { class: "stat-value" }, money(Math.abs(c.owed))), stamp(standing)),
        c.owed > 0 && h("div", { class: "stack" }, ageMeasure({ a: c.due_0_30, b: c.due_31_60, c: c.due_over_60 }, { limit: c.credit_limit }), ageKey({ a: c.due_0_30, b: c.due_31_60, c: c.due_over_60 })),
        h("div", { class: "row" },
          h("button", { class: "btn btn-primary", type: "button", disabled: !ctx.canWrite || c.owed <= 0 || c.opted_out || !c.phone, onclick: () => openReminder(c) }, icon("whatsapp", 18), t("Send reminder")),
          h("button", { class: "btn btn-secondary", type: "button", disabled: !ctx.canWrite, onclick: async () => (await import("../entry.js")).openEntry(ctx, { type: "payment", party: c.name }) }, icon("money", 18), t("Record payment"))),
        c.opted_out && h("p", { class: "hint" }, t("This customer asked not to receive reminders.")),
        !c.phone && c.owed > 0 && h("p", { class: "hint" }, t("Reminders need a phone number for this customer.")),
        h("div", { class: "stack" }, sectionHead(t("Credit limit")), limitLine,
          ctx.isOwner && h("div", null, h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => changeLimit(c) }, icon("lock", 14), c.credit_limit ? t("Change limit") : t("Set a limit")))),
        h("div", { class: "stack" }, sectionHead(t("Statement"), { sub: t("Newest at the bottom. Sales add to what they owe; payments take it away.") }), ledgerHost)));
    detail.scrollTop = 0;
    detail.querySelector(".detail-title")?.focus({ preventScroll: true });
    loadInto(ledgerHost, ctx, () => data.customerLedger(c.id), ({ data: d }) => statement(d), { lines: 4 });
  }

  function statement(d) {
    const rows = [...d.ledger].reverse().slice(-12);
    if (!rows.length) return h("div", null, partialNote(d.pos), stateBlock({ kind: "empty", compact: true, title: t("No entries for this customer yet") }));
    return h("div", { class: "stack" }, partialNote(d.pos),
      spine({
        rows: rows.map((r) => ({ label: dateText(r.date, lang), sub: `${t(r.kind)} · ${r.ref}`, out: r.debit, in: r.credit, balance: r.balance })),
        sides: { out: { label: t("Bought"), tone: "owed" }, in: { label: t("Paid"), tone: "in" } },
        balanceLabel: t("Owes after"), caption: t("Statement"),
      }),
      d.ledger.length > rows.length && h("p", { class: "hint" }, t("Showing the last {n} of {total} entries.", { n: rows.length, total: d.ledger.length })));
  }

  async function changeLimit(c) {
    const pin = await askPin({ title: t("Enter your PIN to change a credit limit"), message: t("Changing a limit affects what this customer can buy on credit.") });
    if (!pin) return;
    const amount = moneyInput({ value: c.credit_limit ?? "", label: t("New credit limit") });
    amount.input.type = "text";
    amount.input.inputMode = "decimal";
    const dlg = openDialog({
      title: t("Credit limit for {name}", { name: c.name }), body: field({ label: t("New limit"), control: amount.input, hint: t("Set to 0 to remove the limit. Urdu digits are fine.") }),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Cancel")),
        actionButton(t("Save"), null, async () => {
          const v = parseAmount(amount.input.value || "0");
          if (v == null) { amount.input.setAttribute("aria-invalid", "true"); amount.input.focus(); return; }
          const r = await data.setCreditLimit(c.id, v, pin);
          c.credit_limit = v || null;
          c.over_limit = Boolean(c.credit_limit && c.owed > c.credit_limit);
          resultToast(r, t("Credit limit updated"));
          dlg.close();
          showDetail(c.id);
        }, { variant: "primary" })],
    });
    setTimeout(() => amount.input.focus(), 30);
  }

  async function openReminder(c) {
    const s = (await data.settings()).data;
    const template = (s.reminders?.template ?? "Assalam o alaikum {name}, aap ki taraf Rs {amount} baqaya hain. - {shop}")
      .replace("{name}", c.name).replace("{amount}", moneyText(c.owed).replace("Rs ", "")).replace("{shop}", s.shopName || ctx.me.shops?.[0]?.name || "");
    const message = h("textarea", { class: "textarea", dir: "auto", rows: 4, maxlength: 600 }, template);
    let when = "now";
    const dlg = openDialog({
      title: t("Remind {name}", { name: c.name }), subtitle: t("Sent on WhatsApp from your shop's number."),
      body: h("div", { class: "stack-lg" },
        field({ label: t("Message"), control: message, hint: t("Written the way you would say it. You can change it.") }),
        h("div", { class: "field" }, h("span", { class: "label" }, t("When")), seg([{ id: "now", label: t("Now") }, { id: "tomorrow", label: t("Tomorrow, 10 am") }], "now", (id) => { when = id; }).el),
        h("p", { class: "hint" }, t("Reminders are not sent between {from} and {to}, and never to customers who opted out.", { from: s.reminders?.quietFrom ?? "21:00", to: s.reminders?.quietTo ?? "09:00" }))),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Cancel")),
        actionButton(t("Send reminder"), "whatsapp", async () => { const r = await data.sendReminder(c, message.value, when === "now" ? null : "tomorrow 10:00"); resultToast(r, t("Reminder sent to {name}", { name: c.name })); dlg.close(); }, { variant: "primary" })],
    });
    setTimeout(() => message.focus(), 30);
  }

  async function remindersPanel() {
    await loadInto(panel, ctx, () => data.reminders(), ({ data: d }) => h("div", { class: "stack" },
      d.items.length
        ? dataTable({
          caption: t("Reminders"), rows: d.items, rowKey: (r) => r.id, sort: null,
          columns: [
            { key: "customer", label: t("Customer"), sort: (r) => r.customer, cell: (r) => h("span", { class: "cell-main", dir: "auto" }, r.customer) },
            { key: "amount", label: t("Amount"), num: true, sort: (r) => r.amount, cell: (r) => money(r.amount) },
            { key: "when", label: t("When"), cell: (r) => r.when },
            { key: "status", label: t("Status"), cell: (r) => h("span", { class: "tag" }, t(r.status)) },
          ],
        }).el
        : stateBlock({ kind: "empty", title: t("No reminders yet"), body: t("Open a customer and choose Send reminder.") }),
      h("p", { class: "hint" }, t("Change the wording and quiet hours in "), h("a", { href: "#/settings/reminders" }, t("Settings")), ".")));
  }
}
