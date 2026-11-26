// Money: sales, purchases, payments and expenses, and the entries waiting for the owner's approval.
import { h, icon, go, tabs, openDialog, may } from "/common/lib.js";
import { t, getLang } from "/common/i18n.js";
import { resultToast } from "/common/data.js";
import { dateText, timeText, moneyText } from "/common/format.js";
import { money, fig, say, stamp, stateBlock, measure, phrase } from "/common/visual.js";
import { niceMax } from "/common/scale.js";
import { pageHead, loadInto, actionButton } from "../ui.js";
import { dataTable } from "../table.js";

const KINDS = [
  { id: "sales", label: "Sales", party: "Customer", pos: true },
  { id: "purchases", label: "Purchases", party: "Supplier", pos: true },
  { id: "payments", label: "Payments", party: "Paid or received" },
  { id: "expenses", label: "Expenses", party: "What for" },
];
const VIA = { voice: ["mic", "Spoken"], tap: ["check", "Tapped"], web: ["monitor", "Typed"], pos: ["monitor", "POS"], import: ["upload", "Imported"] };

function totalsLine(kind, vars) {
  if (kind === "sales") return phrase("{n} sales, {total} in total.", vars);
  if (kind === "purchases") return phrase("{n} purchases, {total} in total.", vars);
  if (kind === "payments") return phrase("{n} payments, {total} in total.", vars);
  return phrase("{n} expenses, {total} in total.", vars);
}

export default async function moneyView(page, route, ctx) {
  const { data } = ctx;
  const lang = getLang();
  const panel = h("div", { class: "panel" });
  const kinds = may(ctx.me, "reports.view") ? KINDS : KINDS.filter((k) => k.id !== "purchases" && k.id !== "expenses");
  const active = route.segments[0] === "approvals" || route.query.tab === "approvals" ? "approvals" : kinds.some((k) => k.id === route.query.tab) ? route.query.tab : "sales";
  const waiting = ctx.status().approvals;

  const tabBar = tabs([...kinds.map((k) => ({ id: k.id, label: t(k.label) })), { id: "approvals", label: t("Waiting for approval"), badge: waiting || null }], active,
    (id) => go(id === "approvals" ? "money/approvals" : `money?tab=${id}`));
  page.replaceChildren(
    pageHead({ title: t("Money"), subtitle: t("Everything that came in and went out, and who recorded it."),
      actions: ctx.canWrite && h("button", { class: "btn btn-primary", type: "button", onclick: async () => (await import("../entry.js")).openEntry(ctx) }, icon("plus", 18), t("New sale, payment or expense")) }),
    tabBar.el, h("div", { class: "tab-panel" }, panel));

  if (active === "approvals") { await approvals(); return; }

  const kind = KINDS.find((k) => k.id === active);
  await loadInto(panel, ctx, () => data.entries(kind.id), ({ data: d }) => {
    const items = d.items;
    if (!items.length) {
      return stateBlock({ kind: "empty", title: t("No {kind} yet", { kind: t(kind.label).toLowerCase() }),
        body: kind.pos ? t("They appear here from your POS, and when you record one in Munshi.") : t("Record one by voice, or choose New sale, payment or expense."),
        action: ctx.canWrite && h("button", { class: "btn btn-primary", type: "button", onclick: async () => (await import("../entry.js")).openEntry(ctx) }, icon("plus", 18), t("New sale, payment or expense")) });
    }
    const live = items.filter((e) => e.status !== "Undone" && e.status !== "Rejected");
    const total = live.reduce((a, e) => a + e.total, 0);
    const unpaid = kind.pos ? live.reduce((a, e) => a + Math.max(0, e.total - e.paid), 0) : 0;
    const sentence = h("span", null, totalsLine(kind.id, { n: fig(live.length), total: money(total) }), " ",
      !unpaid ? null : kind.id === "sales" ? phrase("{amount} of it is still owed by customers.", { amount: money(unpaid) })
        : phrase("{amount} of it is still owed to suppliers.", { amount: money(unpaid) }));
    const visual = kind.pos && total > 0 ? measure({
      parts: [{ key: "paid", value: total - unpaid, pattern: "solid", tone: kind.id === "sales" ? "in" : "out" }, { key: "unpaid", value: unpaid, pattern: "hatch", tone: "owed" }],
      scale: niceMax(total), label: t("{paid} paid, {unpaid} not paid yet.", { paid: moneyText(total - unpaid), unpaid: moneyText(unpaid) }),
    }) : null;
    const table = dataTable({
      caption: t(kind.label), rows: items, rowKey: (e) => e.id, sort: { key: "date", dir: "desc" }, onOpen: openEntry,
      columns: [
        { key: "date", label: t("Date"), sort: (e) => e.date, cell: (e) => dateText(e.date, lang) },
        { key: "party", label: t(kind.party), sort: (e) => e.party.toLowerCase(), cell: (e) => h("div", null, h("div", { class: "cell-main", dir: "auto" }, e.party), h("div", { class: "cell-sub clamp-2", dir: "auto", title: e.detail }, e.detail)) },
        { key: "total", label: t("Total"), num: true, sort: (e) => e.total, cell: (e) => money(e.total, { cls: e.status === "Undone" || e.status === "Rejected" ? "is-struck" : "" }) },
        { key: "status", label: t("Status"), sort: (e) => e.status, cell: (e) => stamp(e.status) },
        { key: "by", label: t("Recorded by"), sort: (e) => e.by, hideBelow: "md", cell: (e) => { const [ic, word] = VIA[e.via] ?? ["user", ""]; return h("span", { class: "via", title: t(word) }, icon(ic, 14), e.by); } },
      ],
      totals: { party: items.length === 1 ? t("1 entry") : t("{n} entries", { n: items.length }), total: money(total) },
    });
    return h("div", { class: "stack-lg" }, say({ sentence, visual }), table.el);
  });

  function openEntry(e) {
    const undoable = ctx.canWrite && e.via !== "pos" && e.status !== "Undone" && e.status !== "Rejected";
    const dlg = openDialog({
      variant: "drawer", title: e.party, subtitle: `${dateText(e.date, lang, { withYear: true })} · ${e.by}`,
      body: h("div", { class: "stack-lg" },
        h("div", { class: "detail-figure" }, h("span", { class: "muted" }, t("Total")), h("div", { class: "stat-value" }, money(e.total)), stamp(e.status)),
        h("dl", { class: "facts" },
          h("dt", null, t("What")), h("dd", { dir: "auto" }, e.detail),
          h("dt", null, t("Paid so far")), h("dd", null, money(e.paid)),
          h("dt", null, t("Recorded")), h("dd", null, t((VIA[e.via] ?? ["", "-"])[1]))),
        undoable && h("div", { class: "row" },
          actionButton(t("Undo"), "undo", async () => { const r = await data.undoEntry(e.id); resultToast(r, t("Undone. The original stays in the activity log.")); dlg.close(); go(`money?tab=${active}`, { replace: true }); })),
        undoable && h("p", { class: "hint" }, t("Undo works for a few minutes after saving. The original stays in the activity log.")),
        e.via === "pos" && h("p", { class: "hint" }, t("This came from your POS. Change it there.")),
      ),
    });
  }

  async function approvals() {
    await loadInto(panel, ctx, () => data.approvals(), ({ data: d }) => {
      if (!d.items.length) {
        return h("div", { class: "stack" }, stateBlock({ kind: "empty", title: t("Nothing is waiting"), body: t("When someone records an entry above the approval limit, it waits here for the owner.") }),
          h("p", { class: "hint" }, t("Change the approval limit in "), h("a", { href: "#/settings/team" }, t("Settings")), "."));
      }
      const scale = niceMax(Math.max(...d.items.map((a) => Math.max(a.amount, a.limit))));
      const host = h("ul", { class: "approvals" });
      const row = (a) => {
        const li = h("li", { class: "approval" },
          h("div", { class: "grow stack" },
            h("div", { class: "spread" }, h("div", null, stamp("waiting"), " ", h("b", { dir: "auto" }, a.detail)), money(a.amount, { cls: "approval-amount" })),
            h("p", { class: "list-sub" }, h("bdi", null, a.by), ` · ${timeText(a.when, lang)} · `, h("q", { dir: "auto" }, a.text)),
            measure({ parts: [{ key: "amount", value: a.amount, pattern: "solid", tone: "alert" }], scale, notch: { value: a.limit, label: t("Limit") }, compact: true,
              label: t("{amount}, above the approval limit of {limit}.", { amount: moneyText(a.amount), limit: moneyText(a.limit) }) }),
            h("p", { class: "hint" }, phrase("{amount} is above the approval limit of {limit}.", { amount: money(a.amount), limit: money(a.limit) }))),
          ctx.isOwner
            ? h("div", { class: "approval-actions" },
              actionButton(t("Approve"), "check", async () => { const r = await data.decide(a.id, "approve"); resultToast(r, t("Approved")); li.remove(); if (!host.children.length) approvals(); }, { variant: "primary", small: true }),
              actionButton(t("Reject"), "x", async () => { const r = await data.decide(a.id, "reject"); resultToast(r, t("Rejected")); li.remove(); if (!host.children.length) approvals(); }, { small: true }))
            : h("p", { class: "hint" }, t("Only the owner can approve.")));
        return li;
      };
      host.append(...d.items.map(row));
      return h("div", { class: "stack-lg" }, host);
    });
  }
}
