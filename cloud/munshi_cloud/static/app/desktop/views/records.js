// Records: the shop's own tables, and "Bring in a file" (old records from a spreadsheet, or a photo of a bill). A new table is one screen:
// a name, then describe it, read a file or add columns by hand, all feeding the same editable column list.
// Tables live in the shop's own database on the shop computer (cloud/munshi_cloud/records.py).
import { h, icon, go, toast, openDialog, confirmDialog, emptyState, errorState, skeleton, setBusy, fmtMoney, fmtNumber, fmtDate, debounce, openMenu, askPin, field, seg } from "/common/lib.js";
import { t, speechLang } from "/common/i18n.js";
import { canSpeak, speak } from "/common/voice.js";
import { pageHead, actionButton } from "../ui.js";

const TYPES = [["text", "Text"], ["integer", "Whole number"], ["number", "Number"], ["money", "Amount (Rs)"], ["date", "Date"], ["boolean", "Yes / no"], ["choice", "One of a few options"]];
const DESIGNERS = ["owner", "accountant"];
const WRITERS = ["owner", "accountant", "salesman"];
const NEW_DAYS = 21;

export default async function records(page, route, ctx) {
  const role = ctx.me.role;
  const canDesign = DESIGNERS.includes(role);
  const canWrite = WRITERS.includes(role);
  const [first, ...rest] = route.segments;
  if (first === "import") return importPage(page, ctx, route.query.mode === "scan" ? "scan" : "file", canWrite);
  if (first === "new") return builder(page, ctx, canDesign);
  if (first) return tablePage(page, ctx, first, { canDesign, canWrite, isOwner: role === "owner", query: route.query });
  return listPage(page, ctx, { canDesign, isOwner: role === "owner" });
}

// ------------------------------------------------------------------ helpers
const api = (ctx) => ctx.api;

function unavailable(error) {
  return error?.status === 501
    ? emptyState({ icon: "monitor", title: t("Records live on the shop computer"), body: t("Open Munshi on the shop computer (Munshi Desktop), or connect this phone to it, to make and use your own tables.") })
    : errorState({ body: error?.message });
}

function formatValue(column, value) {
  if (value == null || value === "") return h("span", { class: "faint" }, "-");
  if (column.type === "money") return fmtMoney(value);
  if (column.type === "integer" || column.type === "number") return fmtNumber(value);
  if (column.type === "date") return fmtDate(value, true);
  if (column.type === "boolean") return value ? t("Yes") : t("No");
  return String(value);
}

function typeName(type) {
  return t((TYPES.find(([k]) => k === type) || [type, type])[1]);
}

// ------------------------------------------------------------------ list
async function listPage(page, ctx, { canDesign, isOwner }) {
  const body = h("div", { class: "stack-lg" }, skeleton(4));
  page.replaceChildren(pageHead({
    title: t("Records"), subtitle: t("Your own tables, for anything the shop keeps track of."),
    actions: h("div", { class: "row" },
      ctx.canWrite && h("button", { class: "btn btn-secondary", type: "button", onclick: () => go("records/import") }, icon("upload", 18), t("Bring in a file")),
      canDesign && h("button", { class: "btn btn-primary", type: "button", onclick: () => go("records/new") }, icon("plus", 18), t("New table"))),
  }), body);
  let data;
  try { data = await api(ctx).get("/api/records"); } catch (error) { body.replaceChildren(unavailable(error)); return; }
  const tables = data.tables;
  if (!tables.length) {
    body.replaceChildren(emptyState({ icon: "list", title: t("No tables yet"),
      body: canDesign ? t("Keep anything here: udhaar, suppliers, orders, staff, expiry dates.") : t("The owner can make tables here for the shop."),
      action: canDesign && h("button", { class: "btn btn-primary", type: "button", onclick: () => go("records/new") }, icon("plus", 18), t("New table")) }));
    return;
  }
  body.replaceChildren(
    h("div", { class: "rec-grid" }, tables.map((tb) => h("button", { class: "rec-card", type: "button", onclick: () => go(`records/${tb.id}`) },
      h("div", { class: "rec-card-title", dir: "auto" }, tb.label),
      tb.description && h("p", { class: "muted", dir: "auto" }, tb.description),
      h("div", { class: "faint" }, (tb.row_count === 1 ? t("1 row") : t("{n} rows", { n: fmtNumber(tb.row_count ?? 0) })), " · ", t("{n} columns", { n: tb.columns.length }))))),
    isOwner && h("p", { class: "faint" }, icon("lock", 14), " ", data.encryption === "sqlcipher" ? t("Kept encrypted on the shop computer.") : t("Kept on the shop computer."), " ",
      h("button", { class: "link-btn", type: "button", onclick: () => downloadBackup(ctx) }, t("Download a backup"))),
    isOwner && archivedSection(ctx));
}

/** Archived tables: restore one, or delete it for good (PIN plus its name typed back). */
function archivedSection(ctx) {
  const host = h("div");
  const section = h("details", { class: "rec-more" }, h("summary", null, t("Archived tables")), host);
  section.addEventListener("toggle", async () => {
    if (!section.open || host.firstChild) return;
    host.replaceChildren(skeleton(2));
    try {
      const all = (await api(ctx).get("/api/records?archived=1")).tables.filter((tb) => tb.archived);
      host.replaceChildren(all.length
        ? h("ul", { class: "list" }, all.map((tb) => h("li", null,
          h("div", { class: "grow" }, h("div", { class: "list-title", dir: "auto" }, tb.label), h("div", { class: "list-sub" }, tb.row_count === 1 ? t("1 row") : t("{n} rows", { n: fmtNumber(tb.row_count ?? 0) }))),
          h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: async () => {
            try { await api(ctx).post(`/api/records/tables/${tb.id}/restore`, {}); toast(t("Table restored.")); go(`records/${tb.id}`); } catch (error) { toast(error.message, { tone: "error" }); }
          } }, icon("undo", 16), t("Restore")),
          h("button", { class: "btn btn-danger btn-sm", type: "button", onclick: () => deleteForGood(ctx, tb) }, icon("trash", 16), t("Delete for good")))))
        : h("p", { class: "muted" }, t("No archived tables.")));
    } catch (error) { host.replaceChildren(unavailable(error)); }
  });
  return section;
}

async function deleteForGood(ctx, table) {
  const pin = await askPin({ title: t("Enter your PIN to delete \"{name}\"", { name: table.label }), message: t("Deleting a table removes all its rows for good.") });
  if (!pin) return;
  const typed = h("input", { class: "input", dir: "auto", autocomplete: "off" });
  const yes = h("button", { class: "btn btn-danger", type: "button", onclick: async () => {
    if (typed.value.trim() !== table.label) { typed.setAttribute("aria-invalid", "true"); toast(t("The name does not match."), { tone: "error" }); return; }
    setBusy(yes, true);
    try {
      const r = await api(ctx).post(`/api/records/tables/${table.id}/delete`, { typed: typed.value.trim(), pin });
      dialog.close();
      toast(r.rows_removed === 1 ? t("Deleted, with 1 row.") : t("Deleted, with {n} rows.", { n: fmtNumber(r.rows_removed) }));
      go("records", { replace: true });
    } catch (error) { toast(error.message, { tone: "error" }); setBusy(yes, false); }
  } }, icon("trash", 16), t("Delete for good"));
  const dialog = openDialog({ title: t("Delete \"{name}\" for good?", { name: table.label }), subtitle: t("This cannot be undone. Type the table's name to confirm."),
    body: field({ label: t("Table name"), control: typed }),
    actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dialog.close() }, t("Keep it")), yes] });
  setTimeout(() => typed.focus(), 30);
}

async function downloadBackup(ctx) {
  const response = await fetch("/api/records/backup", { headers: { Authorization: `Bearer ${ctx.api.token.get()}` } });
  if (!response.ok) { toast(t("The backup could not be made."), { tone: "error" }); return; }
  const blob = await response.blob();
  const name = (response.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/)?.[1] || "munshi-backup.munshibak";
  const a = h("a", { href: URL.createObjectURL(blob), download: name });
  document.body.append(a); a.click(); a.remove();
  toast(t("Backup downloaded. Keep it somewhere safe, with your recovery key."));
}

// ------------------------------------------------------------------ the column list (shared by a new table and "Change columns")
function columnEditor(initial, onChange = () => {}) {
  const columns = [];
  const list = h("div", { class: "rec-cols" });
  const paint = () => { list.replaceChildren(...columns.map(row)); onChange(); };
  function row(col, i) {
    const choicesWrap = h("div", { class: "rec-choices", hidden: col.type !== "choice" },
      h("input", { class: "input", value: (col.choices || []).join(", "), placeholder: t("Options, separated by commas"), dir: "auto", "aria-label": t("Options"),
        oninput: (e) => { col.choices = e.target.value.split(/[,،]/).map((x) => x.trim()).filter(Boolean); } }));
    const kind = h("select", { class: "select", "aria-label": t("Kind of value"), onchange: (e) => { col.type = e.target.value; choicesWrap.hidden = col.type !== "choice"; onChange(); } },
      TYPES.map(([k, label]) => h("option", { value: k, selected: k === col.type }, t(label))));
    return h("div", { class: "rec-col" },
      h("input", { class: "input", value: col.label, maxlength: 80, dir: "auto", "aria-label": t("Column name"), oninput: (e) => { col.label = e.target.value; onChange(); } }),
      h("div", { class: "select-wrap" }, kind, icon("chevron-down", 16)),
      h("button", { class: "btn btn-quiet btn-icon btn-sm", type: "button", "aria-label": t("Remove this column"), onclick: () => { columns.splice(i, 1); paint(); } }, icon("x", 16)),
      choicesWrap);
  }
  const set = (next) => { columns.splice(0, columns.length, ...next.map((c) => ({ choices: [], ...c }))); paint(); };
  const add = () => { columns.push({ label: "", type: "text", choices: [] }); paint(); list.lastElementChild?.querySelector("input")?.focus(); };
  set(initial);
  return {
    el: h("div", { class: "stack" }, list, h("div", null, h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: add }, icon("plus", 16), t("Add a column")))),
    set, add, columns,
    value: () => columns.filter((c) => c.label.trim()).map((c) => ({ label: c.label.trim(), type: c.type, required: !!c.required, choices: c.type === "choice" ? c.choices : [], unit: c.unit || "" })),
  };
}

function adviceBanner(text) {
  return h("div", { class: "banner" }, icon("info", 18), h("p", null, t(text)));
}

// ------------------------------------------------------------------ a conversation with Munshi (new table, or improving one)
function conversation(ctx, { tableId, onResult }) {
  const history = [];
  const log = h("div", { class: "rec-chat", "aria-live": "polite" });
  const chips = h("div", { class: "row" });
  const input = h("input", { class: "input", dir: "auto", placeholder: t("Type your answer"), "aria-label": t("Your answer") });
  const send = h("button", { class: "btn btn-primary", type: "submit" }, icon("send", 18), t("Send"));
  const form = h("form", { class: "rec-ask", onsubmit: (e) => { e.preventDefault(); answer(input.value); } }, input, send);
  const say = (who, text) => { if (text) log.append(h("div", { class: `rec-msg rec-${who}`, dir: "auto" }, who === "munshi" ? t(text) : text)); log.scrollTop = log.scrollHeight; };

  async function turn() {
    setBusy(send, true);
    chips.replaceChildren();
    try {
      const reply = await api(ctx).post("/api/records/design", { conversation: history, ...(tableId ? { table_id: tableId } : {}) });
      say("munshi", reply.say);
      if (reply.question) {
        say("munshi", reply.question);
        history.push({ role: "munshi", text: reply.question });
        chips.replaceChildren(...(reply.suggestions || []).map((s) => h("button", { class: "chip", type: "button", onclick: () => answer(s) }, t(s))));
        form.hidden = false;
        input.focus();
      } else {
        form.hidden = true;
        onResult(reply);
      }
    } catch (error) {
      say("munshi", error.status === 403 ? "Only the owner or accountant can design tables." : "Munshi could not answer just now. Try again.");
    } finally { setBusy(send, false); }
  }
  function answer(text) {
    const value = String(text || "").trim();
    if (!value) return;
    say("owner", value);
    history.push({ role: "owner", text: value });
    input.value = "";
    turn();
  }
  turn();
  return h("div", { class: "stack" }, log, chips, form);
}

// ------------------------------------------------------------------ making a new table: one screen
function builder(page, ctx, canDesign) {
  const back = h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: () => go("records") }, t("Back to records"));
  const body = h("div", { class: "rec-builder stack-lg" });
  page.replaceChildren(pageHead({ title: t("New table"), actions: back }), body);
  if (!canDesign) { body.replaceChildren(emptyState({ icon: "lock", title: t("Only the owner or accountant can make tables") })); return; }

  let file = null;                                   // { text, plan } once a file has been read
  const name = h("input", { class: "input", maxlength: 80, dir: "auto", "aria-label": t("Table name"), placeholder: t("Customers who owe me, Suppliers, Staff…") });
  const previewHost = h("div");
  const editor = columnEditor([], () => paintPreview());
  const paintPreview = () => previewHost.replaceChildren(preview(editor.columns.filter((c) => c.label.trim()), file?.plan));
  const apply = (proposal) => { if (!name.value.trim() && proposal.label) name.value = proposal.label; editor.set(proposal.columns || []); };

  /* Describe it: Munshi asks a short question when it needs to, then fills the column list. */
  const history = [];
  const says = h("div", { class: "rec-chat", "aria-live": "polite" });
  const chips = h("div", { class: "row" });
  const text = h("textarea", { class: "textarea", rows: 2, dir: "auto", maxlength: 600, "aria-label": t("Describe the table"), placeholder: t("For example: customers who owe me money, with their phone and the date") });
  const suggest = actionButton(t("Suggest columns"), "ask", async () => {
    const value = text.value.trim();
    if (!value) { text.focus(); return; }
    history.push({ role: "owner", text: value });
    text.value = "";
    chips.replaceChildren();
    const reply = await api(ctx).post("/api/records/design", { conversation: history });
    says.replaceChildren(reply.say && h("p", { dir: "auto" }, t(reply.say)), reply.question && h("p", { dir: "auto" }, h("b", null, t(reply.question))));
    if (reply.proposal) { file = null; apply(reply.proposal); return; }
    if (reply.question) {
      history.push({ role: "munshi", text: reply.question });
      chips.replaceChildren(...(reply.suggestions || []).map((x) => h("button", { class: "chip", type: "button", onclick: () => { text.value = x; suggest.click(); } }, t(x))));
      text.focus();
    } else says.replaceChildren(h("p", { class: "muted" }, t("Munshi could not suggest columns. Try again with a few words about what you keep.")));
  }, { variant: "secondary" });
  const describePane = h("div", { class: "stack" }, text, h("div", null, suggest), says, chips);

  /* From a file: its headings and first rows become the columns. */
  const picker = h("input", { type: "file", accept: ".csv,text/csv,text/plain", class: "input", "aria-label": t("Choose a CSV file") });
  picker.addEventListener("change", async () => {
    const chosen = picker.files?.[0];
    if (!chosen) return;
    if (chosen.size > 5 * 1024 * 1024) { toast(t("That file is too large (the limit is 5 MB)."), { tone: "error" }); return; }
    const csv = await chosen.text();
    try {
      const plan = await api(ctx).post("/api/records/from-file", { csv, filename: chosen.name });
      file = { text: csv, plan };
      apply(plan.proposal);
    } catch (error) { toast(error.message, { tone: "error" }); }
  });
  const filePane = h("div", { class: "stack" }, h("p", { class: "muted" }, t("Choose a CSV file. The first row must name the columns. In Excel: File, Save As, CSV.")), picker);

  const panes = { describe: describePane, file: filePane, hand: null };
  const source = h("div", { class: "stack" }, describePane);
  const how = seg([{ id: "describe", label: t("Describe it") }, { id: "file", label: t("From a file") }, { id: "hand", label: t("Add columns by hand") }], "describe", (id) => {
    source.replaceChildren(...(panes[id] ? [panes[id]] : []));
    if (id === "hand" && !editor.columns.length) editor.add();
  });

  const create = h("button", { class: "btn btn-primary", type: "button" }, t("Create table"));
  create.addEventListener("click", async () => {
    const value = { label: name.value.trim(), description: "", columns: editor.value() };
    if (!value.label || !value.columns.length) { toast(t("Give the table a name and at least one column."), { tone: "error" }); return; }
    setBusy(create, true);
    try {
      const table = await api(ctx).post("/api/records/tables", value);
      if (file) await bringIn(ctx, table, file.text, editor.columns);
      toast(t("Table created."));
      go(`records/${table.id}`);
    } catch (error) { toast(error.message, { tone: "error" }); } finally { setBusy(create, false); }
  });

  body.replaceChildren(
    h("div", { class: "field" }, h("label", null, t("Table name")), name),
    h("div", { class: "stack" }, how.el, source),
    h("div", { class: "stack" }, h("h3", null, t("Columns")), editor.el),
    h("div", { class: "stack" }, h("h3", null, t("How it will look")), previewHost),
    h("div", { class: "row" }, create));
  setTimeout(() => name.focus(), 30);
}

/** The table as it will look: the column names, and the first rows of the file when one was read. */
function preview(columns, plan) {
  if (!columns.length) return h("p", { class: "muted" }, t("Add a column to see the table."));
  const at = (c) => (c.source && plan ? plan.headings.indexOf(c.source) : -1);
  const rows = plan?.sample?.length ? plan.sample.slice(0, 3) : null;
  const num = (c) => (["money", "integer", "number"].includes(c.type) ? "num" : "");
  return h("div", { class: "table-wrap" }, h("table", { class: "table is-compact" },
    h("thead", null, h("tr", null, columns.map((c) => h("th", { dir: "auto", class: num(c) }, c.label, h("small", { class: "faint" }, ` ${typeName(c.type)}`))))),
    h("tbody", null, rows
      ? rows.map((r) => h("tr", null, columns.map((c) => h("td", { dir: "auto", class: num(c) }, at(c) >= 0 ? r[at(c)] ?? "" : ""))))
      : h("tr", null, columns.map(() => h("td", { class: "faint" }, "…"))))));
}

// ------------------------------------------------------------------ Bring in a file: a spreadsheet of old records, or a photo of a bill or khata page
function importPage(page, ctx, startMode, canWrite) {
  const { data } = ctx;
  let mode = startMode;
  const stage = h("div", { class: "import-stage stack-lg" });
  const modeSeg = seg([{ id: "file", label: t("A CSV file") }, { id: "scan", label: t("A photo of a bill or khata page") }], mode, (id) => { mode = id; choose(); });
  page.replaceChildren(pageHead({ title: t("Bring in a file"), subtitle: t("Munshi reads it, tells you what it found, and saves only after you say yes."),
    actions: h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: () => go("records") }, t("Back to records")) }), modeSeg.el, stage);
  if (!canWrite) { stage.replaceChildren(emptyState({ icon: "lock", title: t("Only the owner, accountant or salesman can bring records in") })); return; }
  choose();

  function choose() {
    const isFile = mode === "file";
    const input = h("input", { type: "file", class: "sr-only", id: "import-file", accept: isFile ? ".csv,text/csv" : "image/*" });
    const zone = h("label", { class: "dropzone", for: "import-file", tabindex: 0 }, icon(isFile ? "upload" : "camera", 28),
      h("b", null, isFile ? t("Choose a file, or drop it here") : t("Choose a photo, or drop it here")),
      h("span", { class: "muted" }, isFile ? t("A CSV with columns such as Date, Customer and Amount. In Excel: File, Save As, CSV.") : t("A bill, an invoice or a page from your khata")));
    zone.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
    for (const type of ["dragover", "dragenter"]) zone.addEventListener(type, (e) => { e.preventDefault(); zone.classList.add("over"); });
    for (const type of ["dragleave", "drop"]) zone.addEventListener(type, () => zone.classList.remove("over"));
    zone.addEventListener("drop", (e) => { e.preventDefault(); if (e.dataTransfer.files[0]) begin(e.dataTransfer.files[0]); });
    input.addEventListener("change", () => input.files[0] && begin(input.files[0]));
    stage.replaceChildren(zone, input, h("p", { class: "muted" }, t("Nothing is saved until you approve the summary.")));
  }

  async function begin(file) {
    stage.replaceChildren(h("p", { class: "muted" }, mode === "file" ? t("Reading {name}…", { name: file.name }) : t("Reading the page…")), skeleton(4));
    try {
      if (mode === "file") summary((await data.importPreview(file)).data);
      else scanned((await data.scanBill(file)).data);
    } catch (error) {
      stage.replaceChildren(errorState({ title: t("We could not read that"), body: error.message, onRetry: choose, actionLabel: t("Choose another file") }));
    }
  }

  function summary(d) {
    const f = d.found;
    const spoken = t("I found {c} customers, {p} products and {s} sales. {i} things need a look before saving.", { c: fmtNumber(f.customers), p: fmtNumber(f.products), s: fmtNumber(f.sales), i: d.issues.length });
    stage.replaceChildren(
      h("div", null, h("h2", null, t("Here is what we found")),
        h("div", { class: "figure-row import-found" }, [[t("Customers"), f.customers], [t("Products"), f.products], [t("Sales"), f.sales]].map(([label, n]) => h("div", null, h("div", { class: "stat-label" }, label), h("div", { class: "stat-value figure" }, fmtNumber(n))))),
        canSpeak && h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: () => speak(spoken, speechLang()) }, icon("speaker", 16), t("Read this to me"))),
      h("div", null, h("h3", null, t("How your columns were matched")), h("div", { class: "table-wrap" }, h("table", { class: "table is-compact" },
        h("thead", null, h("tr", null, h("th", null, t("In your file")), h("th", null, t("Becomes")), h("th", null, t("Example")), h("th", null, t("Match")))),
        h("tbody", null, d.mapping.map((m) => h("tr", null, h("td", null, m.source), h("td", { class: "cell-main" }, t(m.target)), h("td", { class: "muted", dir: "auto" }, m.sample), h("td", null, h("span", { class: `tag ${m.confidence === "high" ? "tag-ok" : "tag-warn"}` }, m.confidence === "high" ? t("Sure") : t("Check"))))))))),
      d.issues.length > 0 && h("div", null, h("h3", null, t("Needs a look")), h("ul", { class: "list" }, d.issues.map((i) => h("li", null, icon("alert", 18), h("div", { class: "grow" }, h("div", { class: "list-title" }, `${t(i.kind)} (${i.count})`), h("div", { class: "list-sub", dir: "auto" }, i.text)))))),
      h("div", { class: "row" },
        h("button", { class: "btn btn-secondary", type: "button", onclick: choose }, t("Choose a different file")),
        actionButton(t("Looks right, continue"), "arrow-right", async () => { await api(ctx).post("/api/import/commit", { id: d.id }); done(); }, { variant: "primary" })));
  }

  function scanned(d) {
    const picked = new Set(d.rows.map((r) => r.id));
    const total = () => d.rows.filter((r) => picked.has(r.id)).reduce((a, r) => a + r.amount, 0);
    const totalEl = h("b", { class: "num" }, fmtMoney(total()));
    stage.replaceChildren(
      h("div", null, h("h2", null, t("We read {n} lines", { n: d.rows.length })), h("p", { class: "muted" }, d.page)),
      h("div", { class: "table-wrap" }, h("table", { class: "table is-compact" },
        h("thead", null, h("tr", null, h("th"), h("th", null, t("Customer")), h("th", null, t("What")), h("th", { class: "num" }, t("Amount")), h("th", null, t("Confidence")))),
        h("tbody", null, d.rows.map((r) => h("tr", null,
          h("td", null, h("input", { type: "checkbox", checked: true, "aria-label": t("Include this line"), onchange: (e) => { e.target.checked ? picked.add(r.id) : picked.delete(r.id); totalEl.textContent = fmtMoney(total()); } })),
          h("td", { class: "cell-main", dir: "auto" }, r.party), h("td", { dir: "auto" }, r.detail), h("td", { class: "num" }, fmtMoney(r.amount)),
          h("td", null, h("span", { class: `tag ${r.confidence >= 0.8 ? "tag-ok" : "tag-warn"}` }, r.confidence >= 0.8 ? t("Sure") : t("Check this line")))))))),
      h("div", { class: "spread" }, h("span", { class: "muted" }, t("Total of the lines you keep")), totalEl),
      h("div", { class: "row" }, h("button", { class: "btn btn-secondary", type: "button", onclick: choose }, t("Try another photo")),
        actionButton(t("Save these lines"), "check", async () => { await data.confirmScan(d.draft_id, [...picked]); done(); }, { variant: "primary" })));
  }

  function done() {
    stage.replaceChildren(h("div", { class: "stack" },
      h("div", { class: "done-mark" }, icon("check", 28)), h("h2", null, t("All done")), h("p", { class: "muted" }, t("Your records are in. Ask Munshi about them any time.")),
      h("div", { class: "row" }, h("button", { class: "btn btn-primary", type: "button", onclick: () => go("customers") }, t("See customers")), h("button", { class: "btn btn-secondary", type: "button", onclick: () => go("daybook") }, t("Back to Today")))));
  }
}

async function bringIn(ctx, table, text, editedColumns) {
  // The file's headings map to the columns as the owner named them; columns they removed are left out.
  const mapping = {};
  for (const col of editedColumns) if (col.source) mapping[col.source] = col.label.trim();
  for (const heading of text.split(/\r?\n/, 1)[0].split(",").map((s) => s.trim().replace(/^"|"$/g, ""))) if (!(heading in mapping)) mapping[heading] = "";
  const check = await api(ctx).post(`/api/records/tables/${table.id}/import`, { csv: text, mapping, dry_run: true });
  if (check.errors?.length) {
    const first = check.errors.slice(0, 5).map((e) => t("Row {row}: {problem}", { row: e.row, problem: e.problem })).join("\n");
    toast(t("The table was made, but some rows need fixing before they can come in.") + "\n" + first, { tone: "error", duration: 12000 });
    return;
  }
  const done = await api(ctx).post(`/api/records/tables/${table.id}/import`, { csv: text, mapping });
  toast(t("{n} rows brought in.", { n: fmtNumber(done.created) }));
}

// ------------------------------------------------------------------ one table
async function tablePage(page, ctx, tableId, { canDesign, canWrite, isOwner }) {
  const host = h("div", { class: "stack" }, skeleton(6));
  page.replaceChildren(host);
  let table;
  try { table = await api(ctx).get(`/api/records/tables/${tableId}`); } catch (error) { host.replaceChildren(unavailable(error)); return; }
  const state = { offset: 0, rows: [], total: 0, search: "" };
  const tableBody = h("div");
  const more = h("button", { class: "btn btn-secondary", type: "button", hidden: true, onclick: () => load(true) }, t("Show more"));
  const searchColumn = table.columns.find((c) => c.type === "text" || c.type === "choice");
  const search = searchColumn && h("input", { class: "input search", type: "search", placeholder: t("Search {name}", { name: searchColumn.label }), "aria-label": t("Search") });
  search?.addEventListener("input", debounce(() => { state.search = search.value.trim(); load(false); }, 250));

  const actions = [];
  if (canWrite) actions.push(h("button", { class: "btn btn-primary", type: "button", onclick: () => rowDialog(ctx, table, null, reload, canDesign) }, icon("plus", 18), t("Add a row")));
  const menuBtn = h("button", { class: "btn btn-secondary", type: "button", "aria-label": t("More") }, icon("more", 18));
  menuBtn.addEventListener("click", () => openMenu(menuBtn, [
    canDesign && { label: t("Improve with Munshi"), icon: "ask", onClick: () => improveDialog(ctx, table, reloadAll) },
    canDesign && { label: t("Change columns"), icon: "edit", onClick: () => columnsDialog(ctx, table, reloadAll) },
    canDesign && { label: t("Bring in rows from a file"), icon: "upload", onClick: () => importDialog(ctx, table, reload) },
    { label: t("Download as CSV"), icon: "download", onClick: () => downloadCsv(ctx, table) },
    isOwner && { label: t("Archive this table"), icon: "trash", onClick: () => archive(ctx, table) },
  ].filter(Boolean)));
  actions.push(menuBtn);

  const young = (Date.now() / 1000 - table.created_at) < NEW_DAYS * 86400;
  host.replaceChildren(
    pageHead({ title: table.label, subtitle: table.description || t("{n} columns", { n: table.columns.length }), actions: h("div", { class: "row" }, ...actions) }),
    h("button", { class: "link-btn", type: "button", onclick: () => go("records") }, t("All records")),
    young && canDesign && h("div", { class: "banner" }, icon("info", 18), h("p", null, t("This table is new. Use it for a few weeks; when something is missing or named oddly, change it. Nothing you entered is lost.")),
      h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => improveDialog(ctx, table, reloadAll) }, t("Improve with Munshi"))),
    search && h("div", { class: "toolbar" }, h("div", { class: "search-wrap" }, icon("search", 18), search)),
    tableBody, more);

  async function load(append) {
    if (!append) { state.offset = 0; state.rows = []; tableBody.replaceChildren(skeleton(4)); }
    const filters = state.search && searchColumn ? [{ column: searchColumn.id, op: "contains", value: state.search }] : [];
    try {
      const page = await api(ctx).post(`/api/records/tables/${table.id}/rows/query`, { filters, limit: 50, offset: state.offset, order_by: "_id", descending: true });
      state.rows = state.rows.concat(page.rows);
      state.total = page.total;
      state.offset = state.rows.length;
      paint();
    } catch (error) { tableBody.replaceChildren(errorState({ body: error.message, onRetry: () => load(false) })); }
  }
  function paint() {
    more.hidden = state.rows.length >= state.total;
    if (!state.rows.length) {
      tableBody.replaceChildren(emptyState({ icon: "list", title: state.search ? t("Nothing matches") : t("No rows yet"), body: canWrite && !state.search ? t("Press Add a row to write the first one.") : null }));
      return;
    }
    tableBody.replaceChildren(h("div", { class: "table-wrap" }, h("table", { class: "table" },
      h("thead", null, h("tr", null, table.columns.map((c) => h("th", { class: ["money", "integer", "number"].includes(c.type) ? "num" : "", dir: "auto" }, c.label)))),
      h("tbody", null, state.rows.map((r) => h("tr", { tabindex: canWrite ? 0 : -1, onclick: () => canWrite && rowDialog(ctx, table, r, reload, canDesign), onkeydown: (e) => { if (e.key === "Enter" && canWrite) rowDialog(ctx, table, r, reload, canDesign); } },
        table.columns.map((c) => h("td", { class: ["money", "integer", "number"].includes(c.type) ? "num" : "", dir: "auto" }, formatValue(c, r[c.id])))))))),
    h("p", { class: "faint" }, t("{shown} of {total} rows", { shown: fmtNumber(state.rows.length), total: fmtNumber(state.total) })));
  }
  function reload() { load(false); }
  function reloadAll() { tablePage(page, ctx, tableId, { canDesign, canWrite, isOwner }); }
  load(false);
  const onChange = (e) => { if (e.detail?.topic === "records") reload(); };
  window.addEventListener("munshi:changed", onChange);
  return () => window.removeEventListener("munshi:changed", onChange);
}

function inputFor(column, value) {
  const common = { class: "input", dir: "auto", "aria-label": column.label };
  if (column.type === "boolean") {
    return h("select", { ...common, class: "select" }, h("option", { value: "" }, "-"), h("option", { value: "true", selected: value === true || value === 1 }, t("Yes")), h("option", { value: "false", selected: value === false || value === 0 }, t("No")));
  }
  if (column.type === "choice") return h("select", { ...common, class: "select" }, h("option", { value: "" }, "-"), column.choices.map((c) => h("option", { value: c, selected: value === c }, c)));
  if (column.type === "date") return h("input", { ...common, type: "date", value: value ?? "" });
  if (["money", "integer", "number"].includes(column.type)) return h("input", { ...common, type: "number", inputmode: "decimal", step: column.type === "integer" ? "1" : "any", value: value ?? "" });
  return h("input", { ...common, type: "text", maxlength: 2000, value: value ?? "" });
}

function rowDialog(ctx, table, row, done, canDelete) {
  const inputs = table.columns.map((c) => [c, inputFor(c, row ? row[c.id] : null)]);
  const body = h("form", { class: "stack", onsubmit: (e) => { e.preventDefault(); save.click(); } },
    inputs.map(([c, el]) => h("div", { class: "field" }, h("label", { dir: "auto" }, c.label, c.required ? " *" : "", c.unit ? ` (${c.unit})` : ""), el)));
  const save = h("button", { class: "btn btn-primary", type: "button" }, row ? t("Save changes") : t("Add"));
  save.addEventListener("click", async () => {
    const values = {};
    for (const [c, el] of inputs) {
      const v = el.value;
      values[c.id] = v === "" ? null : c.type === "boolean" ? v === "true" : v;
    }
    setBusy(save, true);
    try {
      if (row) await api(ctx).post(`/api/records/tables/${table.id}/rows/${row._id}`, { values });
      else await api(ctx).post(`/api/records/tables/${table.id}/rows`, { values });
      dialog.close();
      toast(row ? t("Saved.") : t("Added."));
      done();
    } catch (error) { toast(error.message, { tone: "error" }); } finally { setBusy(save, false); }
  });
  const remove = row && canDelete && h("button", { class: "btn btn-quiet", type: "button", onclick: async () => {
    if (!(await confirmDialog({ title: t("Delete this row?"), message: t("It is removed from the table."), confirmLabel: t("Delete"), danger: true }))) return;
    try { await api(ctx).post(`/api/records/tables/${table.id}/rows/${row._id}/delete`, {}); dialog.close(); done(); } catch (error) { toast(error.message, { tone: "error" }); }
  } }, icon("trash", 16), t("Delete"));
  const dialog = openDialog({ title: row ? t("Edit row") : t("Add a row"), subtitle: table.label, body, actions: [remove, save].filter(Boolean) });
  inputs[0]?.[1].focus();
}

function improveDialog(ctx, table, done) {
  const result = h("div");
  const dialog = openDialog({ title: t("Improve with Munshi"), subtitle: table.label, wide: true, body: h("div", { class: "stack" }, conversation(ctx, { tableId: table.id, onResult: show }), result) });
  function show(reply) {
    const changes = reply.changes || { add_columns: [], rename_columns: [] };
    if (!changes.add_columns.length && !changes.rename_columns.length) { result.replaceChildren(h("p", { class: "muted" }, t("Nothing to change."))); return; }
    const picks = [
      ...changes.add_columns.map((c) => ({ text: t("Add \"{name}\" ({kind})", { name: c.label, kind: typeName(c.type) }), run: () => api(ctx).post(`/api/records/tables/${table.id}/change`, { action: "add_column", column: c }) })),
      ...changes.rename_columns.map((r) => ({ text: t("Rename \"{old}\" to \"{name}\"", { old: table.columns.find((c) => c.id === r.column_id)?.label ?? "", name: r.label }), run: () => api(ctx).post(`/api/records/tables/${table.id}/change`, { action: "rename_column", column_id: r.column_id, label: r.label }) })),
    ].map((p) => ({ ...p, box: h("input", { type: "checkbox", checked: true }) }));
    const apply = h("button", { class: "btn btn-primary", type: "button" }, t("Apply"));
    apply.addEventListener("click", async () => {
      setBusy(apply, true);
      try { for (const p of picks) if (p.box.checked) await p.run(); dialog.close(); toast(t("Table updated.")); done(); }
      catch (error) { toast(error.message, { tone: "error" }); } finally { setBusy(apply, false); }
    });
    result.replaceChildren(h("div", { class: "stack" }, reply.advice && adviceBanner(reply.advice),
      picks.map((p) => h("label", { class: "rec-pick", dir: "auto" }, p.box, p.text)), h("div", { class: "row" }, apply)));
  }
}

function columnsDialog(ctx, table, done) {
  const rows = table.columns.map((c) => {
    const name = h("input", { class: "input", value: c.label, maxlength: 80, dir: "auto", "aria-label": t("Column name") });
    const hide = h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: async () => {
      if (!(await confirmDialog({ title: t("Hide \"{name}\"?", { name: c.label }), message: t("It disappears from the table. What was written in it is kept."), confirmLabel: t("Hide") }))) return;
      try { await api(ctx).post(`/api/records/tables/${table.id}/change`, { action: "hide_column", column_id: c.id }); dialog.close(); done(); } catch (error) { toast(error.message, { tone: "error" }); }
    } }, t("Hide"));
    return { c, name, el: h("div", { class: "rec-colrow" }, name, h("span", { class: "faint" }, typeName(c.type)), hide) };
  });
  const added = columnEditor([]);
  const save = h("button", { class: "btn btn-primary", type: "button" }, t("Save"));
  save.addEventListener("click", async () => {
    setBusy(save, true);
    try {
      for (const r of rows) if (r.name.value.trim() && r.name.value.trim() !== r.c.label) await api(ctx).post(`/api/records/tables/${table.id}/change`, { action: "rename_column", column_id: r.c.id, label: r.name.value.trim() });
      for (const col of added.value()) await api(ctx).post(`/api/records/tables/${table.id}/change`, { action: "add_column", column: { ...col, required: false } });
      dialog.close(); toast(t("Table updated.")); done();
    } catch (error) { toast(error.message, { tone: "error" }); } finally { setBusy(save, false); }
  });
  const dialog = openDialog({ title: t("Change columns"), subtitle: table.label, wide: true, actions: [save],
    body: h("div", { class: "stack" }, rows.map((r) => r.el), h("h3", null, t("New columns")), added.el) });
}

function importDialog(ctx, table, done) {
  const file = h("input", { type: "file", accept: ".csv,text/csv,text/plain", class: "input" });
  const note = h("p", { class: "muted" }, t("The file's first row must use the same column names as this table: {names}.", { names: table.columns.map((c) => c.label).join(", ") }));
  const go2 = h("button", { class: "btn btn-primary", type: "button" }, t("Bring in"));
  go2.addEventListener("click", async () => {
    const chosen = file.files?.[0];
    if (!chosen) return;
    setBusy(go2, true);
    try {
      const text = await chosen.text();
      const check = await api(ctx).post(`/api/records/tables/${table.id}/import`, { csv: text, dry_run: true });
      if (check.errors.length) { note.textContent = check.errors.slice(0, 5).map((e) => t("Row {row}: {problem}", { row: e.row, problem: e.problem })).join("  "); note.className = "field-error"; return; }
      const doneResult = await api(ctx).post(`/api/records/tables/${table.id}/import`, { csv: text });
      dialog.close(); toast(t("{n} rows brought in.", { n: fmtNumber(doneResult.created) })); done();
    } catch (error) { note.textContent = error.message; note.className = "field-error"; } finally { setBusy(go2, false); }
  });
  const dialog = openDialog({ title: t("Bring in rows from a file"), subtitle: table.label, body: h("div", { class: "stack" }, note, file), actions: [go2] });
}

async function downloadCsv(ctx, table) {
  const response = await fetch(`/api/records/tables/${table.id}/export`, { headers: { Authorization: `Bearer ${ctx.api.token.get()}` } });
  if (!response.ok) { toast(t("The file could not be made."), { tone: "error" }); return; }
  const a = h("a", { href: URL.createObjectURL(await response.blob()), download: `${table.label}.csv` });
  document.body.append(a); a.click(); a.remove();
}

async function archive(ctx, table) {
  if (!(await confirmDialog({ title: t("Archive \"{name}\"?", { name: table.label }), message: t("It leaves the list. Its rows are kept."), confirmLabel: t("Archive"), danger: true }))) return;
  try { await api(ctx).post(`/api/records/tables/${table.id}/archive`, {}); toast(t("Table archived.")); go("records"); } catch (error) { toast(error.message, { tone: "error" }); }
}
