// The shop's own database: the owner's tables, rows and backups. Everything here talks to the local service on 127.0.0.1 only.
// Text reaches the page only through createTextNode, never as markup.
const { invoke } = window.__TAURI__.core;
const root = document.getElementById("root");
const state = { tables: [], archived: false, current: null, page: 0, filter: null, editing: null };
let api = null;
const PAGE = 25;
const NUMERIC = ["integer", "number", "money"];
const TYPES = [["text", "Text"], ["integer", "Whole number"], ["number", "Number"], ["money", "Amount"], ["date", "Date"], ["boolean", "Yes / no"], ["choice", "Choice"]];
const OPS = [["eq", "is"], ["ne", "is not"], ["contains", "contains"], ["startswith", "starts with"], ["gt", "more than"], ["lt", "less than"], ["is_null", "is empty"], ["not_null", "is not empty"]];

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (v === true) el.setAttribute(k, "");
    else if (v !== false && v != null) el.setAttribute(k, v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return el;
}

function toast(message, bad = false) {
  const t = h("div", { class: "toast", role: "status" }, message);
  if (bad) t.classList.add("error");
  document.body.append(t);
  setTimeout(() => t.remove(), 4500);
}

async function call(path, method = "GET", body) {
  const response = await fetch(`http://127.0.0.1:${api.port}${path}`, {
    method, headers: { Authorization: `Bearer ${api.secret}`, "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  let data;
  try { data = JSON.parse(text); } catch { data = text; }
  if (!response.ok) throw new Error(data?.error || `Request failed (${response.status})`);
  return data;
}

const guard = (fn) => async (...args) => { try { await fn(...args); } catch (e) { toast(e.message || String(e), true); } };

async function boot() {
  try {
    api = await invoke("start_local_db");
  } catch (e) {
    root.replaceChildren(h("main", {}, h("h1", {}, "Shop data"), h("p", { class: "error" }, String(e)),
      h("p", { class: "hint" }, "Open Munshi's settings (tray icon, then Settings) and check the Python program and the Munshi folder.")));
    return;
  }
  if (api.recovery_key) return showRecovery();
  await reload();
}

function showRecovery() {
  const done = h("button", { class: "primary", type: "button", disabled: true, onclick: () => guard(reload)() }, "I have saved it. Continue");
  const confirmBox = h("input", { type: "checkbox", id: "saved", class: "inline", onchange: (e) => { done.disabled = !e.target.checked; } });
  root.replaceChildren(h("main", {}, h("h1", {}, "Your recovery key"),
    h("p", {}, "This is the only way to open your shop's data on a new computer, or after this one fails. Munshi cannot recover it for you and will not show it again."),
    h("div", { class: "box warn-box" }, h("div", { class: "recovery mono" }, api.recovery_key), h("p", { class: "hint" }, "Write it on paper and keep it somewhere safe. Do not photograph it or save it on this computer.")),
    h("div", { class: "row" }, confirmBox, h("label", { for: "saved", class: "plain" }, "I have written it down")), h("div", { class: "row" }, done)));
}

async function reload() {
  state.tables = (await call(`/api/tables${state.archived ? "?archived=1" : ""}`)).tables;
  if (state.current && state.current !== "__new__" && !state.tables.find((t) => t.id === state.current)) state.current = null;
  render();
}

function render() {
  const list = h("ul", {}, state.tables.map((t) => h("li", {}, h("button", { type: "button", "aria-current": String(state.current === t.id),
    onclick: () => { state.current = t.id; state.page = 0; state.filter = null; state.editing = null; render(); } }, t.label, " ", h("span", { class: "tag" }, String(t.row_count ?? ""))))));
  const side = h("aside", {}, h("h1", {}, "Shop data"), h("p", { class: "hint" }, "Your own tables. They live only on this computer."), list,
    h("div", { class: "row" }, h("button", { class: "primary", type: "button", onclick: () => { state.current = "__new__"; render(); } }, "New table")),
    h("div", { class: "row" }, h("button", { type: "button", onclick: () => { state.archived = !state.archived; state.current = null; guard(reload)(); } }, state.archived ? "Show active" : "Show archived")),
    h("div", { class: "row" }, h("button", { type: "button", onclick: guard(backup) }, "Back up now")), h("p", { class: "hint" }, `Encryption: ${api.encryption}`));
  const content = h("section", { class: "content" });
  if (state.current === "__new__") content.append(newTableForm());
  else if (state.current) content.append(h("p", {}, "Loading…"));
  else content.append(h("h1", {}, "Your tables"), h("p", {}, state.tables.length ? "Choose a table on the left, or create a new one."
    : "You have no tables yet. Create one for anything you want to keep track of: deliveries, rent, temperatures, orders."));
  root.replaceChildren(h("div", { class: "layout" }, side, content));
  if (state.current && state.current !== "__new__") guard(() => showTable(content))();
}

async function backup() {
  const out = await call("/api/backup", "POST", {});
  toast(`Backup saved: ${out.file}`);
}

// ------------------------------------------------------------------ new table
function newTableForm() {
  const columns = h("div", {});
  const addColumn = () => {
    const kind = h("select", {}, TYPES.map(([v, l]) => h("option", { value: v }, l)));
    const choices = h("input", { type: "text", placeholder: "Choices, separated by commas", hidden: true });
    kind.addEventListener("change", () => { choices.hidden = kind.value !== "choice"; });
    const required = h("input", { type: "checkbox", class: "inline" });
    const label = h("input", { type: "text", maxlength: 80 });
    const row = h("div", { class: "colspec" }, h("div", {}, h("label", {}, "Column name"), label), h("div", {}, h("label", {}, "Type"), kind), h("div", {}, h("label", {}, "Needed?"), required),
      h("button", { type: "button", onclick: () => row.remove() }, "Remove"), h("div", { class: "span" }, choices));
    row.collect = () => ({ label: label.value, type: kind.value, required: required.checked, choices: choices.value.split(",").map((s) => s.trim()).filter(Boolean) });
    columns.append(row);
  };
  addColumn();
  const name = h("input", { type: "text", maxlength: 80, placeholder: "For example: Deliveries, Rent register" });
  const description = h("input", { type: "text", maxlength: 200, placeholder: "Optional note" });
  return h("div", {}, h("h1", {}, "New table"), h("label", {}, "Table name"), name, h("label", {}, "What is it for? (optional)"), description,
    h("h2", {}, "Columns"), columns, h("div", { class: "row" }, h("button", { type: "button", onclick: addColumn }, "Add another column")),
    h("div", { class: "row" }, h("button", { class: "primary", type: "button", onclick: guard(async () => {
      const table = await call("/api/tables", "POST", { label: name.value, description: description.value, columns: [...columns.children].map((c) => c.collect()) });
      state.current = table.id;
      toast("Table created.");
      await reload();
    }) }, "Create table"), h("button", { type: "button", onclick: () => { state.current = null; render(); } }, "Cancel")));
}

// ------------------------------------------------------------------ one table
function cell(c, value) {
  return h("td", { class: NUMERIC.includes(c.type) ? "num" : "" }, value === true ? "Yes" : value === false ? "No" : value ?? "");
}

async function showTable(content) {
  const table = await call(`/api/tables/${state.current}`);
  const filters = state.filter ? [state.filter] : [];
  const result = await call(`/api/tables/${table.id}/rows/query`, "POST", { filters, limit: PAGE, offset: state.page * PAGE, descending: true });
  const archived = Boolean(table.archived_at);
  const cols = table.columns;
  const refresh = () => guard(() => showTable(content))();

  const field = (c, value) => {
    const base = { "data-col": c.id };
    if (c.type === "boolean") return h("select", base, h("option", { value: "" }, ""), h("option", { value: "true", selected: value === true }, "Yes"), h("option", { value: "false", selected: value === false }, "No"));
    if (c.type === "choice") return h("select", base, h("option", { value: "" }, ""), c.choices.map((o) => h("option", { value: o, selected: value === o }, o)));
    return h("input", { ...base, type: c.type === "date" ? "date" : "text", inputmode: NUMERIC.includes(c.type) ? "decimal" : "text", value: value ?? "" });
  };
  const form = h("div", { class: "grid2" }, cols.map((c) => h("div", {}, h("label", {}, `${c.label}${c.unit ? ` (${c.unit})` : ""}${c.required ? " *" : ""}`), field(c, state.editing?.[c.id]))));
  const values = () => Object.fromEntries(cols.map((c) => [c.id, form.querySelector(`[data-col="${c.id}"]`).value]));
  const filterColumn = h("select", {}, cols.map((c) => h("option", { value: c.id }, c.label)));
  const filterOp = h("select", {}, OPS.map(([v, l]) => h("option", { value: v }, l)));
  const filterValue = h("input", { type: "text", placeholder: "value" });
  const pages = Math.max(1, Math.ceil(result.total / PAGE));

  const exportCsv = guard(async () => {
    const response = await fetch(`http://127.0.0.1:${api.port}/api/tables/${table.id}/export`, { headers: { Authorization: `Bearer ${api.secret}` } });
    const a = h("a", { href: URL.createObjectURL(new Blob([await response.text()], { type: "text/csv" })), download: `${table.label}.csv` });
    document.body.append(a);
    a.click();
    a.remove();
  });
  const importCsv = guard(async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const text = await file.text();
    const check = await call(`/api/tables/${table.id}/import`, "POST", { csv: text, dry_run: true });
    if (check.errors.length) { toast(`${check.errors.length} problem(s). First: row ${check.errors[0].row}: ${check.errors[0].problem}`, true); return; }
    if (confirm(`Add ${check.would_create} rows to ${table.label}?`)) {
      await call(`/api/tables/${table.id}/import`, "POST", { csv: text });
      toast("Imported.");
      await showTable(content);
    }
    e.target.value = "";
  });

  content.replaceChildren(
    h("h1", {}, table.label, archived ? h("span", { class: "tag" }, "archived") : ""), table.description ? h("p", {}, table.description) : "",
    h("div", { class: "row" },
      !archived && h("button", { type: "button", onclick: guard(async () => { const name = prompt("New table name", table.label); if (name) { await call(`/api/tables/${table.id}/rename`, "POST", { label: name }); await reload(); } }) }, "Rename"),
      !archived && h("button", { type: "button", onclick: guard(async () => { await call(`/api/tables/${table.id}/archive`, "POST", {}); toast("Archived. Its data is kept."); state.current = null; await reload(); }) }, "Archive"),
      archived && h("button", { type: "button", onclick: guard(async () => { await call(`/api/tables/${table.id}/restore`, "POST", {}); state.archived = false; await reload(); }) }, "Restore"),
      archived && h("button", { class: "danger", type: "button", onclick: guard(async () => {
        const typed = prompt(`This deletes all of its rows for good.\nType the table's name to confirm:`);
        if (typed != null) { const out = await call(`/api/tables/${table.id}/delete`, "POST", { typed_label: typed }); toast(`Deleted ${out.rows_deleted} rows.`); state.current = null; await reload(); }
      }) }, "Delete permanently"),
      h("button", { type: "button", onclick: exportCsv }, "Export CSV"),
      !archived && h("label", { class: "plain hint" }, "Import CSV ", h("input", { type: "file", accept: ".csv,text/csv", class: "inline", onchange: importCsv }))),
    !archived && h("div", { class: "box" }, h("h2", { class: "flush" }, state.editing ? "Change this row" : "Add a row"), form,
      h("div", { class: "row" }, h("button", { class: "primary", type: "button", onclick: guard(async () => {
        if (state.editing) await call(`/api/tables/${table.id}/rows/${state.editing._id}`, "POST", { values: values() });
        else await call(`/api/tables/${table.id}/rows`, "POST", { values: values() });
        state.editing = null;
        toast("Saved.");
        await reload();
      }) }, state.editing ? "Save changes" : "Add row"), state.editing && h("button", { type: "button", onclick: () => { state.editing = null; refresh(); } }, "Cancel"))),
    h("div", { class: "row" }, h("span", { class: "hint" }, "Show rows where"), filterColumn, filterOp, filterValue,
      h("button", { type: "button", onclick: () => { state.filter = { column: filterColumn.value, op: filterOp.value, value: filterValue.value }; state.page = 0; refresh(); } }, "Filter"),
      state.filter && h("button", { type: "button", onclick: () => { state.filter = null; state.page = 0; refresh(); } }, "Clear")),
    h("table", {}, h("thead", {}, h("tr", {}, cols.map((c) => h("th", { class: NUMERIC.includes(c.type) ? "num" : "" }, c.label)), h("th", {}, ""))),
      h("tbody", {}, result.rows.map((r) => h("tr", {}, cols.map((c) => cell(c, r[c.id])),
        h("td", {}, !archived && h("button", { type: "button", onclick: () => { state.editing = r; refresh(); } }, "Edit"), " ",
          !archived && h("button", { type: "button", class: "danger", onclick: guard(async () => { if (confirm("Delete this row?")) { await call(`/api/tables/${table.id}/rows/${r._id}/delete`, "POST", {}); await showTable(content); } }) }, "Delete")))))),
    result.rows.length ? "" : h("p", { class: "hint" }, state.filter ? "No rows match." : "No rows yet."),
    h("div", { class: "row" }, h("button", { type: "button", disabled: state.page === 0, onclick: () => { state.page--; refresh(); } }, "Previous"),
      h("span", { class: "hint" }, `${result.total} rows, page ${state.page + 1} of ${pages}`),
      h("button", { type: "button", disabled: state.page + 1 >= pages, onclick: () => { state.page++; refresh(); } }, "Next")));
}

boot();
