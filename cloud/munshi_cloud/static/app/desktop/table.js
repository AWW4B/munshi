// The console's data table: sortable columns, arrow-key movement between rows, Enter to open, a sticky totals row,
// and a compact density for long lists. Cells are nodes built by the caller, so a column can hold a Measure or a Stamp.
import { h, icon } from "/common/lib.js";
import { t } from "/common/i18n.js";

/**
 *   columns  [{ key, label, num, sort: (row) => value, cell: (row) => node|string, head: node, width, hideBelow }]
 *   rows     the data
 *   rowKey   (row) => stable id
 *   onOpen   (row) => void   Enter or click
 *   totals   { [key]: node }  a sticky last row
 *   sort     { key, dir: "asc" | "desc" } the starting order
 *   caption  for screen readers
 *   compact  start in compact density
 *   selected rowKey of the row shown in a side detail
 */
export function dataTable({ columns, rows, rowKey, onOpen, totals, sort, caption, compact = false, selected = null, empty }) {
  let order = sort ?? null;
  let current = selected;
  const table = h("table", { class: `table data-table${compact ? " is-compact" : ""}` });
  const thead = h("thead");
  const tbody = h("tbody");
  const tfoot = totals ? h("tfoot") : null;
  table.append(caption ? h("caption", { class: "sr-only" }, caption) : null, thead, tbody, tfoot);

  function sorted() {
    if (!order) return rows;
    const col = columns.find((c) => c.key === order.key);
    if (!col?.sort) return rows;
    const factor = order.dir === "desc" ? -1 : 1;
    return [...rows].sort((a, b) => {
      const x = col.sort(a), y = col.sort(b);
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      return (typeof x === "string" ? x.localeCompare(y) : x - y) * factor;
    });
  }

  function paintHead() {
    thead.replaceChildren(h("tr", null, columns.map((c) => {
      const state = order?.key === c.key ? (order.dir === "desc" ? "descending" : "ascending") : null;
      const content = c.sort
        ? h("button", { class: "th-sort", type: "button", onclick: () => { order = { key: c.key, dir: order?.key === c.key && order.dir === "desc" ? "asc" : order?.key === c.key ? "desc" : c.num ? "desc" : "asc" }; paint(); } },
          c.head ?? c.label, icon(state === "ascending" ? "chevron-up" : "chevron-down", 14, state ? "" : "is-idle"))
        : c.head ?? c.label;
      return h("th", { scope: "col", class: `${c.num ? "num" : ""}${c.hideBelow ? ` hide-below-${c.hideBelow}` : ""}`, "aria-sort": state ?? (c.sort ? "none" : null) }, content);
    })));
  }

  function paintBody() {
    const list = sorted();
    if (!list.length && empty) { tbody.replaceChildren(h("tr", null, h("td", { colspan: columns.length, class: "table-empty" }, empty))); return; }
    tbody.replaceChildren(...list.map((row, i) => {
      const key = rowKey(row);
      const tr = h("tr", { tabindex: onOpen ? (i === 0 ? "0" : "-1") : null, dataset: { key }, "aria-selected": onOpen && current != null ? String(current === key) : null },
        columns.map((c) => h("td", { class: `${c.num ? "num" : ""}${c.hideBelow ? ` hide-below-${c.hideBelow}` : ""}` }, c.cell(row))));
      if (onOpen) tr.addEventListener("click", (e) => { if (!e.target.closest("button, a, input")) onOpen(row); });
      return tr;
    }));
  }

  function paintFoot() {
    if (!tfoot) return;
    tfoot.replaceChildren(h("tr", null, columns.map((c) => h("td", { class: `${c.num ? "num" : ""}${c.hideBelow ? ` hide-below-${c.hideBelow}` : ""}` }, totals[c.key] ?? ""))));
  }

  function paint() { paintHead(); paintBody(); paintFoot(); }

  tbody.addEventListener("keydown", (e) => {
    const tr = e.target.closest("tr[tabindex]");
    if (!tr) return;
    const all = [...tbody.querySelectorAll("tr[tabindex]")];
    const at = all.indexOf(tr);
    const move = (n) => { const next = all[Math.max(0, Math.min(all.length - 1, n))]; if (!next) return; tr.tabIndex = -1; next.tabIndex = 0; next.focus(); e.preventDefault(); };
    if (e.key === "ArrowDown") move(at + 1);
    else if (e.key === "ArrowUp") move(at - 1);
    else if (e.key === "Home") move(0);
    else if (e.key === "End") move(all.length - 1);
    else if (e.key === "Enter" && onOpen) { e.preventDefault(); onOpen(sorted().find((r) => rowKey(r) === tr.dataset.key), { keyboard: true }); }
  });

  paint();
  const wrap = h("div", { class: "table-wrap" }, table);
  return {
    el: wrap,
    setCompact(on) { table.classList.toggle("is-compact", on); },
    select(key) {
      current = key;
      for (const tr of tbody.querySelectorAll("tr[data-key]")) tr.setAttribute("aria-selected", String(tr.dataset.key === key));
    },
    focusRow(key) { tbody.querySelector(`tr[data-key="${CSS.escape(key)}"]`)?.focus(); },
  };
}

/** A density switch for a table's toolbar. */
export function densityToggle(table, compact = false) {
  const btn = h("button", { class: "btn btn-quiet btn-sm", type: "button", "aria-pressed": String(compact), onclick: () => {
    compact = !compact;
    btn.setAttribute("aria-pressed", String(compact));
    table.setCompact(compact);
  } }, icon("list", 16), t("Compact"));
  return btn;
}
