// Customers: who owes what, how old it is, and the actions that follow (remind, record a payment, set a limit).
import { h, icon, go, tabs, fmtMoney, moneyEl, fmtDate, field, moneyInput, openDialog, askPin, toast, previewTag, toCsv, downloadText, debounce, emptyState, seg } from "/common/lib.js";
import { t } from "/common/i18n.js";
import { resultToast } from "/common/data.js";
import { pageHead, loadInto, sectionHead, mono, ageBar, ageLegend, meter, statusTag, actionButton } from "../ui.js";

const oldest = (c) => (c.due_over_60 > 0 ? "over60" : c.due_31_60 > 0 ? "mid" : c.owed > 0 ? "new" : "none");

export default async function customers(page, route, ctx) {
  const { data } = ctx;
  const panel = h("div", { class: "panel" });
  let list = [];
  let partial = false;
  let closeDrawer = null;

  const active = route.query.tab === "reminders" ? "reminders" : "customers";
  const tabBar = tabs([{ id: "customers", label: t("Customers") }, { id: "reminders", label: t("Reminders") }], active, (id) => go(id === "reminders" ? "customers?tab=reminders" : "customers"));

  page.replaceChildren(
    pageHead({ title: t("Customers"), subtitle: t("People who buy on credit, and what they owe you."), actions: [
      h("button", { class: "btn btn-secondary", type: "button", onclick: () => list.length && downloadText("munshi-customers.csv", toCsv([t("Customer"), t("Owes"), t("0 to 30 days"), t("31 to 60 days"), t("Over 60 days")], list.map((c) => [c.name, c.owed, c.due_0_30, c.due_31_60, c.due_over_60]))) }, icon("download", 18), t("Export")),
    ] }),
    tabBar.el, h("div", { class: "tab-panel" }, panel));

  if (active === "reminders") { await remindersPanel(); return; }

  /* ---------- Customers list ---------- */
  await loadInto(panel, ctx, () => data.customers(), ({ data: d, preview }) => {
    list = d.list;
    partial = Boolean(d.partial);
    const state = { q: "", filter: "all" };
    const body = h("div");
    const search = h("input", { class: "input search", type: "search", placeholder: t("Search customers"), "aria-label": t("Search customers") });
    const filters = seg([{ id: "all", label: t("Everyone") }, { id: "owing", label: t("Owing") }, { id: "over60", label: t("Over 60 days") }, ...(list.some((c) => c.credit_limit) ? [{ id: "limit", label: t("Over limit") }] : [])], "all", (id) => { state.filter = id; paint(); });
    const paint = () => {
      const rows = list.filter((c) => c.name.toLowerCase().includes(state.q) && (state.filter === "all" || (state.filter === "owing" && c.owed > 0) || (state.filter === "over60" && c.due_over_60 > 0) || (state.filter === "limit" && c.credit_limit && c.owed > c.credit_limit)))
        .sort((a, b) => b.owed - a.owed);
      const hasLimit = list.some((c) => c.credit_limit);
      body.replaceChildren(rows.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
        h("thead", null, h("tr", null, h("th", null, t("Customer")), h("th", { class: "num" }, t("Owes")), h("th", null, t("How old")), hasLimit && h("th", null, t("Credit limit")))),
        h("tbody", null, rows.map((c) => h("tr", { tabindex: 0, onclick: () => go(`customers/${encodeURIComponent(c.id)}`), onkeydown: (e) => { if (e.key === "Enter") go(`customers/${encodeURIComponent(c.id)}`); } },
          h("td", null, h("div", { class: "who" }, mono(c.name, oldest(c) === "over60" ? "owe" : ""), h("div", null, h("div", { class: "cell-main", dir: "auto" }, c.name), c.last_sale_date && h("div", { class: "cell-sub" }, `${t("Last sale")} ${fmtDate(c.last_sale_date)}`)))),
          h("td", { class: "num" }, moneyEl(c.owed)),
          h("td", null, { over60: h("span", { class: "tag tag-owe" }, t("Over 60 days")), mid: h("span", { class: "tag tag-warn" }, t("31 to 60 days")), new: h("span", { class: "tag tag-ok" }, t("Recent")), none: h("span", { class: "faint" }, t("Paid up")) }[oldest(c)]),
          hasLimit && h("td", { class: "limit-cell" }, c.credit_limit ? h("div", null, meter(c.owed / c.credit_limit, c.owed > c.credit_limit ? "owe" : c.owed / c.credit_limit > 0.8 ? "warn" : ""), h("small", { class: "faint num" }, `${Math.round((c.owed / c.credit_limit) * 100)}% of ${fmtMoney(c.credit_limit)}`)) : h("span", { class: "faint" }, "-"))))))) :
        emptyState({ icon: "customers", title: t("No customers match"), body: t("Try a different name or filter.") }));
    };
    search.addEventListener("input", debounce(() => { state.q = search.value.trim().toLowerCase(); paint(); }, 120));
    paint();
    return h("div", { class: "stack" },
      preview && h("div", null, previewTag()),
      h("div", { class: "toolbar" }, h("div", { class: "search-wrap" }, icon("search", 18), search), filters.el),
      body,
      partial && h("p", { class: "hint" }, t("Showing customers who currently owe you money.")));
  });

  if (route.segments[0]) openCustomer(list.find((c) => c.id === decodeURIComponent(route.segments[0])) ?? { id: route.segments[0], name: decodeURIComponent(route.segments[0]), owed: 0, due_0_30: 0, due_31_60: 0, due_over_60: 0 });
  return () => closeDrawer?.();

  /* ---------- Customer drawer ---------- */
  function openCustomer(c) {
    const ledgerHost = h("div");
    const stmtHead = sectionHead(t("Statement"));
    const limitHost = h("div");
    const paintLimit = () => limitHost.replaceChildren(c.credit_limit
      ? h("div", { class: "stack" }, h("div", { class: "spread" }, h("span", { class: "muted" }, t("Credit limit")), h("b", { class: "num" }, fmtMoney(c.credit_limit))), meter(c.owed / c.credit_limit, c.owed > c.credit_limit ? "owe" : ""), h("p", { class: "hint" }, c.owed > c.credit_limit ? t("Over the limit by {amount}", { amount: fmtMoney(c.owed - c.credit_limit) }) : t("{amount} left before the limit", { amount: fmtMoney(c.credit_limit - c.owed) })))
      : h("p", { class: "muted" }, t("No credit limit is set for this customer.")));
    paintLimit();

    const body = h("div", { class: "stack-lg" },
      h("div", null, h("div", { class: "muted" }, t("Owes you")), h("div", { class: "stat-value" }, moneyEl(c.owed)), h("div", { class: "drawer-age" }, ageBar({ a: c.due_0_30, b: c.due_31_60, c: c.due_over_60 }), ageLegend({ a: c.due_0_30, b: c.due_31_60, c: c.due_over_60 }))),
      h("div", { class: "row" },
        h("button", { class: "btn btn-primary", type: "button", disabled: !ctx.canWrite || c.owed <= 0 || c.opted_out, onclick: () => openReminder(c) }, icon("whatsapp", 18), t("Send reminder")),
        h("button", { class: "btn btn-secondary", type: "button", disabled: !ctx.canWrite, onclick: async () => (await import("../entry.js")).openEntry(ctx, { type: "payment", party: c.name }) }, icon("money", 18), t("Record payment")),
        h("button", { class: "btn btn-quiet", type: "button", onclick: () => toast(`${t("Preview only")}: ${t("sharing statements is not connected yet.")}`) }, icon("share", 18), t("Share statement"))),
      c.opted_out && h("div", { class: "banner" }, icon("info", 18), h("p", null, t("This customer asked not to receive reminders."))),
      h("div", { class: "stack" }, limitHost, ctx.me.role === "owner" && h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => changeLimit(c, paintLimit) }, icon("lock", 14), c.credit_limit ? t("Change limit") : t("Set a limit"))),
      h("div", null, stmtHead, ledgerHost));

    const dlg = openDialog({ variant: "drawer", title: c.name, subtitle: c.phone ?? undefined, body, onClose: () => { closeDrawer = null; if (location.hash.startsWith("#/customers/")) go("customers", { replace: true }); } });
    closeDrawer = () => dlg.close();
    // The "Preview" tag belongs only to sample data, so it is added after the ledger has said which kind it is.
    loadInto(ledgerHost, ctx, () => data.customerLedger(c.id).then((r) => { if (r.preview) stmtHead.firstElementChild.append(previewTag()); return r; }), ({ data: d }) => h("div", { class: "table-wrap" }, h("table", { class: "table" },
      h("thead", null, h("tr", null, h("th", null, t("Date")), h("th", null, t("What")), h("th", { class: "num" }, t("Amount")), h("th", { class: "num" }, t("Balance")))),
      h("tbody", null, d.ledger.slice(0, 8).map((r) => h("tr", null, h("td", { class: "num" }, fmtDate(r.date)), h("td", null, h("div", { class: "cell-main" }, t(r.kind)), h("div", { class: "cell-sub" }, r.ref)), h("td", { class: "num" }, r.debit ? moneyEl(r.debit) : h("span", { class: "delta-up" }, `- ${fmtMoney(r.credit)}`)), h("td", { class: "num" }, fmtMoney(r.balance))))))), { lines: 3 });
  }

  async function changeLimit(c, repaint) {
    const pin = await askPin({ title: t("Enter your PIN to change a credit limit"), message: t("Changing a limit affects what this customer can buy on credit.") });
    if (!pin) return;
    const money = moneyInput({ value: c.credit_limit ?? "", label: t("New credit limit") });
    const dlg = openDialog({
      title: t("Credit limit for {name}", { name: c.name }), body: field({ label: t("New limit"), control: money.input, hint: t("Set to 0 to remove the limit.") }),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Cancel")),
        actionButton(t("Save limit"), null, async () => { const v = Number(money.input.value) || 0; const r = await data.setCreditLimit(c.id, v, pin); c.credit_limit = v || null; resultToast(r, t("Credit limit updated")); repaint(); dlg.close(); }, { variant: "primary" })],
    });
    setTimeout(() => money.input.focus(), 30);
  }

  async function openReminder(c) {
    const s = (await data.settings()).data;
    const template = (s.reminders?.template ?? "Assalam o alaikum {name}, aap ki taraf Rs {amount} baqaya hain. - {shop}").replace("{name}", c.name).replace("{amount}", c.owed.toLocaleString("en-IN")).replace("{shop}", ctx.me.shops?.[0]?.name ?? "");
    const message = h("textarea", { class: "textarea", dir: "auto", rows: 4, maxlength: 600 }, template);
    let when = "now";
    const dlg = openDialog({
      title: t("Remind {name}", { name: c.name }), subtitle: t("Sent on WhatsApp from your shop's number."),
      body: h("div", { class: "stack-lg" },
        field({ label: t("Message"), control: message, hint: t("Written the way you would say it. You can change it.") }),
        h("div", { class: "field" }, h("span", { class: "label" }, t("When")), seg([{ id: "now", label: t("Now") }, { id: "tomorrow", label: t("Tomorrow, 10 am") }], "now", (id) => { when = id; }).el),
        h("p", { class: "hint" }, t("Reminders are not sent between {from} and {to}, and never to customers who opted out.", { from: "9 pm", to: "9 am" }))),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Cancel")),
        actionButton(t("Send reminder"), "whatsapp", async () => { const r = await data.sendReminder(c, message.value, when === "now" ? null : "tomorrow 10:00"); resultToast(r, t("Reminder sent to {name}", { name: c.name }), `${t("Preview only")}: ${t("nothing was sent to {name}.", { name: c.name })}`); dlg.close(); }, { variant: "primary" })],
    });
    setTimeout(() => message.focus(), 30);
  }

  async function remindersPanel() {
    await loadInto(panel, ctx, () => data.reminders(), ({ data: d, preview }) => h("div", { class: "stack" },
      preview && h("div", null, previewTag()),
      d.items.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
        h("thead", null, h("tr", null, h("th", null, t("Customer")), h("th", { class: "num" }, t("Amount")), h("th", null, t("When")), h("th", null, t("Status")))),
        h("tbody", null, d.items.map((r) => h("tr", null, h("td", { class: "cell-main" }, r.customer), h("td", { class: "num" }, fmtMoney(r.amount)), h("td", null, r.when), h("td", null, statusTag(r.status))))))) : emptyState({ icon: "bell", title: t("No reminders yet"), body: t("Open a customer and choose Send reminder."), }),
      h("p", { class: "hint" }, t("Change the wording, schedule and quiet hours in "), h("a", { href: "#/settings/reminders" }, t("Settings")), ".")));
  }
}
