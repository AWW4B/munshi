// Stock: what to reorder, what to sell first, and everything on the shelf.
// Products are counted in different units, so the shared scale is "times the reorder level": the notch is the reorder level.
import { h, icon, go, tabs, openDialog, field, debounce, may } from "/common/lib.js";
import { t, getLang } from "/common/i18n.js";
import { resultToast } from "/common/data.js";
import { dateText, quantityText, numberText, toWesternDigits } from "/common/format.js";
import { niceMax, stockStanding } from "/common/scale.js";
import { money, fig, say, stamp, measure, stateBlock, phrase } from "/common/visual.js";
import { pageHead, loadInto, actionButton } from "../ui.js";
import { dataTable } from "../table.js";

const times = (n) => `${Number(n.toFixed(1))}×`;

export default async function stock(page, route, ctx) {
  const { data } = ctx;
  const lang = getLang();
  const panel = h("div", { class: "panel" });
  const active = ["low", "expiring", "all"].includes(route.query.tab) ? route.query.tab : "low";
  const tabBar = tabs([{ id: "low", label: t("Running low") }, { id: "expiring", label: t("Expiring") }, { id: "all", label: t("All products") }], active, (id) => go(`stock?tab=${id}`));
  page.replaceChildren(pageHead({ title: t("Stock"), subtitle: t("What to reorder, what to sell first, and what is on the shelf.") }), tabBar.el, h("div", { class: "tab-panel" }, panel));

  await loadInto(panel, ctx, () => data.stock(), ({ data: s }) => {
    const byName = new Map(s.items.map((p) => [p.name, p]));
    if (!s.items.length) return stateBlock({ kind: "empty", title: t("No products yet"), body: t("Products appear here from your POS."),
      action: ctx.isOwner && h("button", { class: "btn btn-secondary", type: "button", onclick: () => go("settings/connections") }, t("Set up"), icon("arrow-right", 14)) });
    if (active === "low") return lowPanel(s.low.rows, byName);
    if (active === "expiring") return expiringPanel(s.expiring.rows, byName);
    return allPanel(s.items);
  }, { what: t("Stock is read from your POS through the shop computer.") });

  function levelMeasure(qty, level, scale, compact = true) {
    return measure({
      parts: [{ key: "qty", value: Math.max(0, qty / level), pattern: qty <= level ? "hatch" : "solid", tone: qty <= level ? "alert" : "ink" }],
      scale, notch: { value: 1, label: t("Reorder") }, compact, format: times,
      label: t("{qty} in stock; reorder at {level}.", { qty: numberText(qty), level: numberText(level) }),
    });
  }

  function lowPanel(rows, byName) {
    if (!rows.length) return stateBlock({ kind: "empty", title: t("Nothing needs reordering"), body: t("Products appear here when they fall to their reorder level.") });
    const out = rows.filter((r) => r.quantity <= 0).length;
    const scale = Math.max(2, niceMax(Math.max(...rows.map((r) => r.quantity / (r.low_stock_level || 1)))));
    const sentence = h("span", null, rows.length === 1 ? t("1 product is at or below its reorder level.") : phrase("{n} products are at or below their reorder level.", { n: fig(rows.length) }), " ",
      out ? (out === 1 ? t("1 of them is out of stock.") : phrase("{n} of them are out of stock.", { n: fig(out) })) : null);
    const table = dataTable({
      caption: t("Running low"), rows, rowKey: (r) => `${r.product_name}|${r.unit_name}`, sort: { key: "share", dir: "asc" },
      onOpen: (r) => { const p = byName.get(r.product_name); if (p) openProduct(p); },
      columns: [
        { key: "name", label: t("Product"), sort: (r) => r.product_name.toLowerCase(), cell: (r) => h("span", { class: "cell-main", dir: "auto" }, r.product_name) },
        { key: "qty", label: t("In stock"), num: true, sort: (r) => r.quantity, cell: (r) => h("span", { class: `figure${r.quantity <= 0 ? " tone-owed" : ""}` }, quantityText(r.quantity, r.unit_name)) },
        { key: "share", label: t("Against reorder level"), head: h("span", { class: "th-stack" }, t("Against reorder level"), h("span", { class: "scale-caption" }, h("bdi", { dir: "ltr" }, `0 – ${times(scale)}`))),
          sort: (r) => r.quantity / (r.low_stock_level || 1), cell: (r) => levelMeasure(r.quantity, r.low_stock_level || 1, scale) },
        { key: "level", label: t("Reorder at"), num: true, sort: (r) => r.low_stock_level, hideBelow: "md", cell: (r) => h("span", { class: "figure muted" }, numberText(r.low_stock_level)) },
      ],
    });
    return h("div", { class: "stack-lg" }, say({ sentence }), table.el,
      h("p", { class: "hint" }, t("Each bar shows the stock as a multiple of its reorder level, on the same scale for every product. The upright mark is the reorder level.")));
  }

  function expiringPanel(rows, byName) {
    if (!rows.length) return stateBlock({ kind: "empty", title: t("Nothing expires in the next 30 days"), body: t("Dated stock appears here 30 days before it expires. Sell the oldest first.") });
    const expired = rows.filter((r) => r.days_to_expiry < 0).length;
    const sentence = h("span", null, rows.length === 1 ? t("1 batch expires within 30 days.") : phrase("{n} batches expire within 30 days.", { n: fig(rows.length) }), " ",
      expired ? (expired === 1 ? t("1 of them has already expired.") : phrase("{n} of them have already expired.", { n: fig(expired) })) : t("Sell these first."));
    const table = dataTable({
      caption: t("Expiring"), rows, rowKey: (r) => `${r.product_name}|${r.expiry_date}`, sort: { key: "days", dir: "asc" },
      onOpen: (r) => { const p = byName.get(r.product_name); if (p) openProduct(p); },
      columns: [
        { key: "name", label: t("Product"), sort: (r) => r.product_name.toLowerCase(), cell: (r) => h("span", { class: "cell-main", dir: "auto" }, r.product_name) },
        { key: "expiry", label: t("Expires"), sort: (r) => r.expiry_date, cell: (r) => dateText(r.expiry_date, lang, { withYear: true }) },
        { key: "days", label: t("Time left"), sort: (r) => r.days_to_expiry, cell: (r) => h("span", { class: "row-tight" }, stamp(r.days_to_expiry < 0 ? "expired" : "expiring"), " ",
          r.days_to_expiry < 0 ? "" : h("span", { class: "figure" }, r.days_to_expiry === 1 ? t("1 day") : t("{n} days", { n: r.days_to_expiry }))) },
        { key: "left", label: t("Quantity left"), num: true, sort: (r) => r.quantity_left, cell: (r) => h("span", { class: "figure" }, numberText(r.quantity_left)) },
      ],
    });
    return h("div", { class: "stack-lg" }, say({ sentence }), table.el);
  }

  function allPanel(items) {
    const body = h("div");
    const search = h("input", { class: "input", type: "search", placeholder: t("Search products"), "aria-label": t("Search products") });
    const scale = Math.max(2, niceMax(Math.min(10, Math.max(...items.filter((p) => p.low_stock_level > 0).map((p) => p.quantity / p.low_stock_level), 1))));
    const paint = (q = "") => {
      const rows = items.filter((p) => p.name.toLowerCase().includes(q) || p.category.toLowerCase().includes(q) || p.sku.toLowerCase().includes(q));
      body.replaceChildren(dataTable({
        caption: t("All products"), rows, rowKey: (p) => p.id, sort: { key: "name", dir: "asc" }, onOpen: openProduct, compact: rows.length > 40,
        empty: t("No products match."),
        columns: [
          { key: "name", label: t("Product"), sort: (p) => p.name.toLowerCase(), cell: (p) => h("div", null, h("div", { class: "cell-main", dir: "auto" }, p.name), h("div", { class: "cell-sub" }, [p.sku, p.category].filter(Boolean).join(" · "))) },
          { key: "qty", label: t("In stock"), num: true, sort: (p) => p.quantity, cell: (p) => h("span", { class: "figure" }, quantityText(p.quantity, p.unit)) },
          { key: "share", label: t("Against reorder level"), hideBelow: "lg", head: h("span", { class: "th-stack" }, t("Against reorder level"), h("span", { class: "scale-caption" }, h("bdi", { dir: "ltr" }, `0 – ${times(scale)}`))),
            sort: (p) => (p.low_stock_level ? p.quantity / p.low_stock_level : null), cell: (p) => (p.low_stock_level > 0 ? levelMeasure(Math.min(p.quantity, p.low_stock_level * scale), p.low_stock_level, scale) : h("span", { class: "faint" }, t("No reorder level"))) },
          { key: "standing", label: t("Standing"), cell: (p) => { const days = p.next_expiry ? Math.round((new Date(`${p.next_expiry}T00:00:00`) - new Date()) / 86_400_000) : null; const s = stockStanding(p, days); return s ? stamp(s) : h("span", { class: "faint" }, "-"); } },
          { key: "price", label: t("Price"), num: true, sort: (p) => p.price, hideBelow: "md", cell: (p) => money(p.price) },
        ],
      }).el);
    };
    search.addEventListener("input", debounce(() => paint(search.value.trim().toLowerCase()), 120));
    paint();
    return h("div", { class: "stack" }, h("div", { class: "toolbar" }, h("div", { class: "search-wrap" }, icon("search", 18), search)), body);
  }

  function openProduct(p) {
    const dlg = openDialog({
      variant: "drawer", title: p.name, subtitle: [p.sku, p.category].filter(Boolean).join(" · "),
      body: h("div", { class: "stack-lg" },
        h("div", { class: "row" },
          h("div", { class: "detail-figure" }, h("span", { class: "muted" }, t("In stock")), h("div", { class: "stat-value figure" }, quantityText(p.quantity, p.unit))),
          h("div", { class: "detail-figure" }, h("span", { class: "muted" }, t("Price")), h("div", { class: "stat-value" }, money(p.price)))),
        p.pending_change ? h("p", { class: "hint" }, t("A correction of {n} is saved in Munshi and not yet in the POS.", { n: numberText(p.pending_change) })) : null,
        p.low_stock_level > 0 && levelMeasure(p.quantity, p.low_stock_level, Math.max(2, niceMax(p.quantity / p.low_stock_level)), false),
        p.batches.length
          ? h("div", { class: "stack" }, h("h3", null, t("Batches")), dataTable({ caption: t("Batches"), rows: p.batches, rowKey: (b) => `${b.batch}|${b.expiry}`, sort: { key: "expiry", dir: "asc" },
            columns: [
              { key: "batch", label: t("Batch"), cell: (b) => b.batch },
              { key: "expiry", label: t("Expires"), sort: (b) => b.expiry, cell: (b) => dateText(b.expiry, lang, { withYear: true }) },
              { key: "left", label: t("Left"), num: true, sort: (b) => b.left, cell: (b) => h("span", { class: "figure" }, numberText(b.left)) },
            ] }).el, h("p", { class: "hint" }, t("Sell the batch that expires first.")))
          : h("p", { class: "muted" }, t("No dated batches for this product.")),
        ctx.canWrite && h("div", { class: "row" },
          may(ctx.me, "stock.adjust") && h("button", { class: "btn btn-secondary", type: "button", onclick: () => adjust(p, dlg) }, icon("edit", 18), t("Correct the stock count")),
          h("button", { class: "btn btn-quiet", type: "button", onclick: async () => { dlg.close(); (await import("../entry.js")).openEntry(ctx, { type: "purchase" }); } }, icon("plus", 18), t("Record a purchase")))),
    });
  }

  function adjust(p, parent) {
    const qty = h("input", { class: "input num", type: "text", inputmode: "decimal", value: String(p.quantity), "aria-label": t("Counted quantity") });
    const reason = h("input", { class: "input", dir: "auto", placeholder: t("Counted the shelf, damaged, returned…") });
    const error = h("p", { class: "field-error", hidden: true }, t("Write the count as a number."));
    const dlg = openDialog({
      title: t("Correct the stock count"), subtitle: p.name,
      body: h("div", { class: "stack" }, field({ label: t("Quantity on the shelf now"), control: qty, hint: p.unit ? t("In {unit}. Urdu digits are fine.", { unit: p.unit }) : t("Urdu digits are fine.") }), error, field({ label: t("Reason"), control: reason })),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, t("Cancel")),
        actionButton(t("Save"), null, async () => {
          const counted = Number(toWesternDigits(qty.value).replace(/[,\s]/g, ""));
          if (!Number.isFinite(counted) || qty.value.trim() === "") { error.hidden = false; qty.setAttribute("aria-invalid", "true"); qty.focus(); return; }
          if (counted === p.quantity) { dlg.close(); return; }
          const r = await data.adjustStock(p.id, counted - p.quantity, reason.value);
          resultToast(r, t("Stock count saved"));
          dlg.close(); parent.close();
        }, { variant: "primary" })],
    });
    setTimeout(() => qty.select(), 30);
  }
}
