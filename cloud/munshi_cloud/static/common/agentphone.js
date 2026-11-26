// The phone has no pages to drive, so what the assistant decided to do is done through the same API the pages use, and the answer says
// plainly what changed. Entries on the phone go through its own entry card (the entry intent), not through here.
//
// run(act, { api, data }) -> { status, title, rows, code, name }
//   status: "done" (title + rows say what changed) | "desktop" (this is a task for the shop computer's screen) | "problem" (code, name)
// Nothing here reads the screen or clicks anything. Security-related controls are never reached by any of these calls.

const norm = (s) => String(s ?? "").replace(/\s+/g, " ").trim().toLowerCase();
const same = (a, b) => norm(a) === norm(b);
const num = (v) => Number(String(v ?? "").replace(/[,\s]/g, "").replace(/[٠-٩]/g, (d) => d.charCodeAt(0) - 0x660).replace(/[۰-۹]/g, (d) => d.charCodeAt(0) - 0x6f0));
const problem = (code, name = "") => ({ status: "problem", code, name });

/** The one item whose name best matches: an exact name, else the only one that contains it. */
function pick(list, name, key) {
  const exact = list.filter((x) => same(key(x), name));
  if (exact.length === 1) return { item: exact[0] };
  const part = list.filter((x) => norm(key(x)).includes(norm(name)));
  if (exact.length > 1 || part.length > 1) return { many: (exact.length ? exact : part).slice(0, 4).map(key) };
  return part.length === 1 ? { item: part[0] } : {};
}

function valueFor(column, text) {
  if (column.type === "boolean") return /^(yes|haan|ہاں|true|1)$/i.test(String(text).trim());
  if (["money", "integer", "number"].includes(column.type)) { const n = num(text); return Number.isFinite(n) ? n : text; }
  return text;
}

async function findTable(api, name, archived = false) {
  const tables = (await api.get(`/api/records${archived ? "?archived=1" : ""}`)).tables.filter((t) => Boolean(t.archived) === archived);
  return pick(tables, name, (x) => x.label);
}

async function tableWithColumns(api, name) {
  const found = await findTable(api, name);
  if (!found.item) return { problem: found.many ? problem("many", found.many.join(", ")) : problem("no_table", name) };
  return { table: await api.get(`/api/records/tables/${found.item.id}`) };
}

function columnOf(table, label) {
  const found = pick(table.columns, label, (c) => c.label);
  return found.item ?? null;
}

async function setStock(act, { api, data }, relative) {
  const items = (await data.stock()).data.items;
  const found = pick(items, act.item, (p) => p.name);
  if (!found.item) return problem(found.many ? "many" : "no_product", found.many ? found.many.join(", ") : act.item);
  const p = found.item;
  const target = relative ? p.quantity + num(act.number) : num(act.number);
  if (!Number.isFinite(target) || target < 0) return problem("bad_number", String(act.number));
  if (target !== p.quantity) await data.adjustStock(p.id, target - p.quantity, act.note || "Munshi");
  return { status: "done", title: p.name, rows: [["Before", `${p.quantity} ${p.unit || ""}`.trim()], ["Now", `${target} ${p.unit || ""}`.trim()]] };
}

async function createTable(act, { api }) {
  const columns = (act.columns || []).filter((c) => String(c.label).trim()).map((c) => ({ label: String(c.label).trim(), type: c.type || "text", required: false,
    choices: c.type === "choice" ? String(c.options || "").split(/[,،]/).map((x) => x.trim()).filter(Boolean) : [], unit: "" }));
  if (!act.table || !columns.length) return problem("missing", "table name and columns");
  const table = await api.post("/api/records/tables", { label: act.table, description: "", columns });
  return { status: "done", title: table.label ?? act.table, rows: [["Columns", columns.map((c) => c.label).join(", ")]] };
}

async function rowsOf(api, table) {
  return (await api.post(`/api/records/tables/${table.id}/rows/query`, { filters: [], limit: 50, offset: 0, order_by: "_id", descending: true })).rows;
}

function valuesFor(table, values) {
  const out = {};
  for (const v of values || []) {
    const column = columnOf(table, v.column);
    if (!column) return { missing: v.column };
    out[column.id] = valueFor(column, v.value);
  }
  return { values: out };
}

function pickRow(rows, table, which) {
  if (/^\d{1,3}$/.test(String(which).trim())) return rows[Number(which) - 1] ?? null;
  const want = norm(which);
  return rows.find((r) => table.columns.some((c) => norm(r[c.id]).includes(want))) ?? null;
}

async function rowAction(act, { api }, kind) {
  const got = await tableWithColumns(api, act.table);
  if (got.problem) return got.problem;
  const { table } = got;
  if (kind === "add") {
    const v = valuesFor(table, act.values);
    if (v.missing) return problem("no_column", v.missing);
    await api.post(`/api/records/tables/${table.id}/rows`, { values: v.values });
    return { status: "done", title: table.label, rows: (act.values || []).map((x) => [x.column, x.value]) };
  }
  const row = pickRow(await rowsOf(api, table), table, act.row);
  if (!row) return problem("no_row", String(act.row));
  if (kind === "delete") {
    await api.post(`/api/records/tables/${table.id}/rows/${row._id}/delete`, {});
    return { status: "done", title: table.label, rows: [["Deleted row", String(act.row)]] };
  }
  const v = valuesFor(table, act.values);
  if (v.missing) return problem("no_column", v.missing);
  await api.post(`/api/records/tables/${table.id}/rows/${row._id}`, { values: { ...Object.fromEntries(table.columns.map((c) => [c.id, row[c.id] ?? null])), ...v.values } });
  return { status: "done", title: table.label, rows: (act.values || []).map((x) => [x.column, x.value]) };
}

async function columnAction(act, { api }, kind) {
  const got = await tableWithColumns(api, act.table);
  if (got.problem) return got.problem;
  const { table } = got;
  if (kind === "rename") {
    const column = columnOf(table, act.column);
    if (!column) return problem("no_column", act.column);
    await api.post(`/api/records/tables/${table.id}/change`, { action: "rename_column", column_id: column.id, label: act.new_name });
    return { status: "done", title: table.label, rows: [[column.label, act.new_name]] };
  }
  const label = act.column || act.new_name;
  const type = act.column_type || "text";
  await api.post(`/api/records/tables/${table.id}/change`, { action: "add_column", column: { label, type, required: false, choices: type === "choice" ? String(act.options || "").split(/[,،]/).map((x) => x.trim()).filter(Boolean) : [], unit: "" } });
  return { status: "done", title: table.label, rows: [["New column", label]] };
}

async function archive(act, { api }, restore) {
  const found = await findTable(api, act.table, restore);
  if (!found.item) return problem(found.many ? "many" : "no_table", found.many ? found.many.join(", ") : act.table);
  await api.post(`/api/records/tables/${found.item.id}/${restore ? "restore" : "archive"}`, {});
  return { status: "done", title: found.item.label, rows: [[restore ? "Restored" : "Archived", found.item.label]] };
}

/** Does what the assistant decided, through the API. Unknown or screen-only actions are handed to the shop computer. */
export async function run(act, deps) {
  try {
    switch (act?.name) {
      case "set_stock": return await setStock(act, deps, false);
      case "add_stock": return await setStock(act, deps, true);
      case "create_table": return await createTable(act, deps);
      case "add_row": return await rowAction(act, deps, "add");
      case "edit_row": return await rowAction(act, deps, "edit");
      case "delete_row": return await rowAction(act, deps, "delete");
      case "rename_column": return await columnAction(act, deps, "rename");
      case "add_column": return await columnAction(act, deps, "add");
      case "archive_table": return await archive(act, deps, false);
      case "restore_table": return await archive(act, deps, true);
      default: return { status: "desktop", name: act?.name ?? "" };
    }
  } catch (error) {
    return { status: "problem", code: error?.status === 501 ? "records_on_shop_computer" : "failed", name: error?.message ?? "" };
  }
}

export const _internal = { pick, valueFor, pickRow };
