// Money: sales, purchases, payments and expenses, plus entries waiting for the owner's approval.
import { h, icon, go, tabs, fmtMoney, moneyEl, fmtDate, ago, previewTag, emptyState, toast, openDialog } from "/common/lib.js";
import { t } from "/common/i18n.js";
import { resultToast } from "/common/data.js";
import { pageHead, loadInto, statusTag, actionButton } from "../ui.js";

const KINDS = [
  { id: "sales", label: "Sales", party: "Customer" },
  { id: "purchases", label: "Purchases", party: "Supplier" },
  { id: "payments", label: "Payments", party: "Paid or received" },
  { id: "expenses", label: "Expenses", party: "What for" },
];
const viaIcon = { voice: "mic", tap: "check", web: "monitor" };
const viaLabel = { voice: "Spoken", tap: "Tapped", web: "Typed" };

export default async function money(page, route, ctx) {
  const { data } = ctx;
  const panel = h("div", { class: "panel" });
  const active = route.query.tab ?? "sales";
  const approvalsCount = (await data.approvals().catch(() => ({ data: { items: [] } }))).data.items.length;

  const tabBar = tabs([...KINDS.map((k) => ({ id: k.id, label: t(k.label) })), { id: "approvals", label: t("Waiting for approval"), badge: approvalsCount || null }], active, (id) => go(`money?tab=${id}`));
  page.replaceChildren(
    pageHead({ title: t("Money"), subtitle: t("Everything that came in and went out, and who recorded it."), actions: ctx.canWrite && h("button", { class: "btn btn-primary", type: "button", onclick: async () => (await import("../entry.js")).openEntry(ctx) }, icon("plus", 18), t("New entry")) }),
    tabBar.el, h("div", { class: "tab-panel" }, panel));

  if (active === "approvals") {
    await loadInto(panel, ctx, () => data.approvals(), ({ data: d, preview }) => {
      const host = h("ul", { class: "list approvals" });
      const row = (a) => {
        const li = h("li", { class: "approval" },
          h("div", { class: "grow" }, h("div", { class: "list-title", dir: "auto" }, a.detail), h("div", { class: "list-sub" }, `${a.by} · ${ago(a.when)} · `, h("span", { dir: "auto" }, `"${a.text}"`)), h("div", { class: "list-sub" }, t("{amount} is over {by}'s limit of {limit}", { amount: fmtMoney(a.amount), by: a.by.split(" ")[0], limit: fmtMoney(a.limit) }))),
          h("div", { class: "num approval-amount" }, moneyEl(a.amount)),
          ctx.me.role === "owner" && h("div", { class: "row" },
            actionButton(t("Approve"), "check", async () => { const r = await data.decide(a.id, "approve"); resultToast(r, t("Approved")); li.remove(); }, { variant: "primary", small: true }),
            actionButton(t("Reject"), "x", async () => { const r = await data.decide(a.id, "reject"); resultToast(r, t("Rejected")); li.remove(); }, { small: true })));
        return li;
      };
      host.append(...d.items.map(row));
      return h("div", { class: "stack" }, preview && h("div", null, previewTag()), d.items.length ? host : emptyState({ icon: "inbox", title: t("Nothing is waiting"), body: t("When a salesman records a sale above their limit, it appears here for you to approve.") }),
        h("p", { class: "hint" }, t("Set the approval limit in "), h("a", { href: "#/settings/team" }, t("Settings")), "."));
    });
    return;
  }

  const kind = KINDS.find((k) => k.id === active) ?? KINDS[0];
  await loadInto(panel, ctx, () => data.entries(kind.id), ({ data: d, preview }) => {
    const items = d.items;
    const total = items.reduce((a, e) => a + e.total, 0);
    return h("div", { class: "stack" },
      preview && h("div", null, previewTag()),
      items.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
        h("thead", null, h("tr", null, h("th", null, t("Date")), h("th", null, t(kind.party)), h("th", { class: "num" }, t("Total")), (kind.id === "sales" || kind.id === "purchases") && h("th", null, t("Status")), h("th", null, t("Recorded by")))),
        h("tbody", null, items.map((e) => h("tr", { tabindex: 0, onclick: () => openEntry(e), onkeydown: (ev) => { if (ev.key === "Enter") openEntry(e); } },
          h("td", { class: "num" }, fmtDate(e.date)),
          h("td", null, h("div", { class: "cell-main", dir: "auto" }, e.party), h("div", { class: "cell-sub", dir: "auto" }, e.detail)),
          h("td", { class: "num" }, moneyEl(e.total)),
          (kind.id === "sales" || kind.id === "purchases") && h("td", null, statusTag(e.status)),
          h("td", null, h("span", { class: "via", title: t(viaLabel[e.via] ?? "") }, icon(viaIcon[e.via] ?? "user", 14), e.by))))),
        h("tfoot", null, h("tr", null, h("td", { colspan: 2, class: "muted" }, t("{n} entries", { n: items.length })), h("td", { class: "num" }, h("b", null, fmtMoney(total))), h("td"), h("td")))))
        : emptyState({ icon: "money", title: t("No entries yet"), body: t("Record one by voice, or choose New entry."), }));
  });

  function openEntry(e) {
    const dlg = openDialog({
      variant: "drawer", title: e.party, subtitle: `${fmtDate(e.date, true)} · ${e.by}`,
      body: h("div", { class: "stack-lg" },
        h("div", null, h("div", { class: "muted" }, t("Total")), h("div", { class: "stat-value" }, moneyEl(e.total))),
        h("dl", { class: "facts" }, h("dt", null, t("What")), h("dd", { dir: "auto" }, e.detail), h("dt", null, t("Paid so far")), h("dd", { class: "num" }, fmtMoney(e.paid)), h("dt", null, t("Recorded")), h("dd", null, t(viaLabel[e.via] ?? "-"))),
        ctx.canWrite && h("div", { class: "row" },
          actionButton(t("Undo this entry"), "undo", async () => { const r = await data.undoEntry(e.id); resultToast(r, t("Entry undone. The original stays in the activity log.")); dlg.close(); }),
          h("button", { class: "btn btn-quiet", type: "button", onclick: () => toast(`${t("Preview only")}: ${t("editing entries is not connected yet.")}`) }, icon("edit", 18), t("Correct it"))),
        h("p", { class: "hint" }, t("Undoing keeps the original entry in the activity log and adds a reversing entry."))),
    });
  }
}
