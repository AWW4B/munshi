// Stock: what is running low, what is about to expire, and everything on the shelf.
import { h, icon, go, tabs, fmtNumber, fmtMoney, fmtDate, previewTag, emptyState, openDialog, field, debounce } from "/common/lib.js";
import { t } from "/common/i18n.js";
import { resultToast } from "/common/data.js";
import { pageHead, loadInto, actionButton } from "../ui.js";

export default async function stock(page, route, ctx) {
  const { data } = ctx;
  const panel = h("div", { class: "panel" });
  const active = ["low", "expiring", "all"].includes(route.query.tab) ? route.query.tab : "low";
  const tabBar = tabs([{ id: "low", label: t("Running low") }, { id: "expiring", label: t("Expiring") }, { id: "all", label: t("All products") }], active, (id) => go(`stock?tab=${id}`));
  page.replaceChildren(pageHead({ title: t("Stock"), subtitle: t("What to reorder, what to sell first, and what is on the shelf.") }), tabBar.el, h("div", { class: "tab-panel" }, panel));

  await loadInto(panel, ctx, () => data.stock(), (s) => {
    if (active === "low") return lowPanel(s.low);
    if (active === "expiring") return expiringPanel(s.expiring);
    return allPanel(s.all);
  });

  function lowPanel({ rows, preview }) {
    return h("div", { class: "stack" }, preview && h("div", null, previewTag()),
      rows.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
        h("thead", null, h("tr", null, h("th", null, t("Product")), h("th", { class: "num" }, t("In stock")), h("th", { class: "num" }, t("Alert at")), h("th"))),
        h("tbody", null, rows.map((r) => h("tr", null,
          h("td", { class: "cell-main", dir: "auto" }, r.product_name),
          h("td", { class: "num" }, h("span", { class: r.quantity <= 0 ? "delta-down" : "" }, `${fmtNumber(r.quantity)} ${r.unit_name ?? ""}`)),
          h("td", { class: "num muted" }, fmtNumber(r.low_stock_level)),
          h("td", { class: "num" }, ctx.canWrite && h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: async () => (await import("../entry.js")).openEntry(ctx, { type: "purchase" }) }, t("Reorder"))))))))
        : emptyState({ icon: "stock", title: t("Everything is stocked"), body: t("Products appear here when they fall to their alert level.") }));
  }

  function expiringPanel({ rows, preview }) {
    const tone = (d) => (d < 0 ? "tag-owe" : d <= 30 ? "tag-warn" : "tag-ok");
    return h("div", { class: "stack" }, preview && h("div", null, previewTag()),
      rows.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
        h("thead", null, h("tr", null, h("th", null, t("Product")), h("th", null, t("Expires")), h("th", null, t("Time left")), h("th", { class: "num" }, t("Quantity left")))),
        h("tbody", null, rows.map((r) => h("tr", null,
          h("td", { class: "cell-main", dir: "auto" }, r.product_name), h("td", { class: "num" }, fmtDate(r.expiry_date, true)),
          h("td", null, h("span", { class: `tag ${tone(r.days_to_expiry)}` }, r.days_to_expiry < 0 ? t("Expired") : t("{n} days", { n: r.days_to_expiry }))),
          h("td", { class: "num" }, fmtNumber(r.quantity_left)))))))
        : emptyState({ icon: "clock", title: t("Nothing is expiring soon"), body: t("Medicines and other dated stock appear here 30 days before they expire. Sell the oldest first.") }));
  }

  function allPanel({ items, preview }) {
    const body = h("div");
    const search = h("input", { class: "input search", type: "search", placeholder: t("Search products"), "aria-label": t("Search products") });
    const paint = (q = "") => {
      const rows = items.filter((p) => p.name.toLowerCase().includes(q) || p.category.toLowerCase().includes(q));
      body.replaceChildren(rows.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
        h("thead", null, h("tr", null, h("th", null, t("Product")), h("th", null, t("Category")), h("th", { class: "num" }, t("In stock")), h("th", { class: "num" }, t("Price")))),
        h("tbody", null, rows.map((p) => h("tr", { tabindex: 0, onclick: () => openProduct(p), onkeydown: (e) => { if (e.key === "Enter") openProduct(p); } },
          h("td", null, h("div", { class: "cell-main", dir: "auto" }, p.name), h("div", { class: "cell-sub" }, p.sku)), h("td", { class: "muted" }, p.category),
          h("td", { class: "num" }, h("span", { class: p.quantity <= p.low_stock_level ? "delta-down" : "" }, `${fmtNumber(p.quantity)} ${p.unit}`)),
          h("td", { class: "num" }, fmtMoney(p.price))))))) : emptyState({ icon: "search", title: t("No products match") }));
    };
    search.addEventListener("input", debounce(() => paint(search.value.trim().toLowerCase()), 120));
    paint();
    return h("div", { class: "stack" }, preview && h("div", null, previewTag()), h("div", { class: "toolbar" }, h("div", { class: "search-wrap" }, icon("search", 18), search)), body);
  }

  function openProduct(p) {
    const dlg = openDialog({
      variant: "drawer", title: p.name, subtitle: `${p.sku} · ${p.category}`,
      body: h("div", { class: "stack-lg" },
        h("div", { class: "row" }, h("div", null, h("div", { class: "muted" }, t("In stock")), h("div", { class: "stat-value num" }, `${fmtNumber(p.quantity)} ${p.unit}`)), h("div", null, h("div", { class: "muted" }, t("Price")), h("div", { class: "stat-value num" }, fmtMoney(p.price)))),
        h("div", null, h("h3", null, t("Batches"), " ", previewTag()), h("table", { class: "table" }, h("thead", null, h("tr", null, h("th", null, t("Batch")), h("th", { class: "num" }, t("Expires")), h("th", { class: "num" }, t("Left")))), h("tbody", null, p.batches.map((b) => h("tr", null, h("td", null, b.batch), h("td", { class: "num" }, fmtDate(b.expiry, true)), h("td", { class: "num" }, fmtNumber(b.left))))))),
        ctx.canWrite && h("button", { class: "btn btn-secondary", type: "button", onclick: () => adjust(p, dlg) }, icon("edit", 18), t("Correct the stock count")),
        h("p", { class: "hint" }, t("Stock is sold oldest-expiry first."))),
    });
  }

  function adjust(p, parent) {
    const qty = h("input", { class: "input num", type: "number", step: "any", value: p.quantity, "aria-label": t("Counted quantity") });
    const reason = h("input", { class: "input", dir: "auto", placeholder: t("Counted the shelf, damaged, returned…") });
    const dlg = openDialog({
      title: t("Correct the stock count"), subtitle: p.name,
      body: h("div", { class: "stack" }, field({ label: t("Quantity on the shelf now"), control: qty }), field({ label: t("Reason"), control: reason })),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Cancel")),
        actionButton(t("Save count"), null, async () => { const r = await data.adjustStock(p.id, Number(qty.value) - p.quantity, reason.value); resultToast(r, t("Stock updated")); dlg.close(); parent.close(); }, { variant: "primary" })],
    });
    setTimeout(() => qty.select(), 30);
  }
}
