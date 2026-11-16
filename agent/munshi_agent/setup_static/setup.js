"use strict";
const $ = (id) => document.getElementById(id);
const token = location.hash.slice(1) || sessionStorage.getItem("munshi-local-token") || "";
if (token) sessionStorage.setItem("munshi-local-token", token);
history.replaceState(null, "", "/");
let state, schemaVersion = "", mappingVersion = "", filesVersion = "", pendingVersion = "", queryVersion = "", editMapping = {}, busy = false;

function el(tag, text, cls) { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (cls) node.className = cls; return node; }
function button(text, action, secondary = false) { const node = el("button", text, secondary ? "secondary" : ""); node.onclick = () => attempt(action); return node; }
function error(message) { $("error").textContent = message || ""; $("error").hidden = !message; }
async function api(path, data) {
  const response = await fetch("/api/" + path, { method: data === undefined ? "GET" : "POST", headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" }, ...(data === undefined ? {} : {body: JSON.stringify(data)}) });
  if (!response.ok) { let message = "Open the private setup link printed in the agent terminal."; try { message = (await response.json()).error || message; } catch {} throw new Error(message); }
  return response.json();
}
async function attempt(fn) { if (busy) return; busy = true; error(""); try { await fn(); await refresh(); } catch (e) { error(e.message); } finally { busy = false; } }
async function propose(action, payload = {}) { await api("propose", {action, payload}); await refresh(); $("approvals").scrollIntoView({behavior:"smooth",block:"start"}); }
function output(value) {
  const host = $("result"); host.replaceChildren();
  if (Array.isArray(value?.columns) && Array.isArray(value?.rows)) {
    const wrap = el("div", undefined, "table-scroll"), table = el("table"), head = el("tr");
    value.columns.forEach(c => head.append(el("th", c))); table.append(head);
    value.rows.forEach(row => { const tr = el("tr"); row.forEach(v => tr.append(el("td", v === null ? "—" : String(v)))); table.append(tr); });
    wrap.append(table); host.append(wrap); if (!value.rows.length) host.append(el("p", "No matching rows.", "small"));
    if (value.note) host.append(el("p", value.note, "small"));
  } else host.append(el("pre", JSON.stringify(value, null, 2)));
}
function approvals() {
  const signature = JSON.stringify(state.pending.map(p => p.id));
  if (signature === pendingVersion) return;
  pendingVersion = signature;
  $("approvals").replaceChildren(...state.pending.map(request => {
    const card = el("section", undefined, "approval");
    card.append(el("div", "WAITING FOR YOUR PERMISSION · ONE USE · EXPIRES IN 60 SECONDS", "step-label"), el("p", request.description));
    const details = el("details"), summary = el("summary", "See exactly what this step accesses"); details.append(summary, el("pre", JSON.stringify(request.details, null, 2))); card.append(details);
    for (const allow of [true, false]) card.append(button(allow ? "Allow once" : "Deny", async () => {
      const result = await api("decision", {id:request.id, allow});
      output(result.approved ? result.result || {approved:true, note:"Query approved. Results will return to Munshi."} : {approved:false, note:"Nothing was accessed."});
    }, !allow));
    return card;
  }));
}
function files() {
  const signature = JSON.stringify(state.scan);
  if (signature === filesVersion) return; filesVersion = signature;
  const host = $("files"); host.replaceChildren();
  if (!state.scan) return;
  host.append(el("p", `${state.scan.databases.length} database candidate(s) · ${state.scan.sources.length} source files`, "small"));
  if (state.scan.truncated) host.append(el("p", "Search limit reached. Choose a narrower folder to inspect more files.", "small"));
  state.scan.databases.forEach(db => { const row = el("div", undefined, "file-row"); row.append(el("span", db.relative), button(db.supported ? "Review connection" : "Check format", () => propose("connect", {path:db.path}), true)); host.append(row); });
  if (state.scan.sources.length) {
    const detail = el("details"); detail.append(el("summary", "Inspect selected POS code (optional)"));
    state.scan.sources.forEach(file => { const row = el("div", undefined, "file-row"); row.append(el("span", file.relative), button("Review file access", () => propose("source", {paths:[file.path]}), true)); detail.append(row); }); host.append(detail);
  }
}
function schemas() {
  const signature = JSON.stringify(state.schema); if (signature === schemaVersion) return; schemaVersion = signature;
  $("schema-tables").replaceChildren(); if (!state.schema) return;
  state.schema.tables.forEach(table => {
    const detail = el("details"); detail.append(el("summary", `${table.name} · ${table.columns.length} columns`));
    detail.append(el("p", table.columns.map(c => `${c.name} (${c.type || "untyped"})`).join(" · "), "small"));
    if (table.foreign_keys.length) detail.append(el("pre", JSON.stringify(table.foreign_keys, null, 2)));
    const row = el("div", undefined, "row"); row.append(button("Review sample access", () => propose("sample", {table:table.name}), true), button("Review row count", () => propose("count", {table:table.name}), true)); detail.append(row); $("schema-tables").append(detail);
  });
}
function option(value, label) { const o = el("option", label); o.value = value; return o; }
function mappings() {
  const signature = JSON.stringify([state.schema, state.mapping]); if (signature === mappingVersion) return; mappingVersion = signature;
  editMapping = JSON.parse(JSON.stringify(state.mapping || {})); drawMapping();
}
function drawMapping() {
  const host = $("mapping"); host.replaceChildren(); if (!state.schema) return;
  Object.entries(state.catalog).forEach(([name, dataset]) => {
    const details = el("details"); details.open = Boolean(editMapping[name]); details.append(el("summary", name.replaceAll("_", " ")), el("p", dataset.description, "small"));
    const select = el("select"); select.setAttribute("aria-label", `${name} source table`); select.append(option("", "Not connected")); state.schema.tables.forEach(t => select.append(option(t.name, t.name))); select.value = editMapping[name]?.table || "";
    select.onchange = () => { if (select.value) editMapping[name] = {table:select.value, columns:{}}; else delete editMapping[name]; drawMapping(); };
    details.append(select);
    const entry = editMapping[name];
    if (entry) dataset.columns.forEach(column => {
      const row = el("div", undefined, "mapping-row"), label = el("label", column.name.replaceAll("_", " ")); label.title = column.description;
      const field = el("select"); field.id = `map-${name}-${column.name}`; label.htmlFor = field.id; field.append(option("", "Not mapped"));
      const table = state.schema.tables.find(t => t.name === entry.table);
      table?.columns.forEach(c => field.append(option(c.name, c.name))); field.value = entry.columns[column.name] || "";
      field.onchange = () => { if (field.value) entry.columns[column.name] = field.value; else delete entry.columns[column.name]; };
      row.append(label, field); details.append(row);
    });
    host.append(details);
  });
}
function queryOptions() {
  const signature = JSON.stringify(state.approved_mapping); if (signature === queryVersion) return; queryVersion = signature;
  const selected = $("query-dataset").value;
  $("query-dataset").replaceChildren(...Object.keys(state.approved_mapping || {}).map(name => option(name, name.replaceAll("_", " "))));
  if (state.approved_mapping?.[selected]) $("query-dataset").value = selected;
  queryFields();
}
function queryFields() { $("query-field").replaceChildren(...Object.keys(state.approved_mapping?.[$("query-dataset").value]?.columns || {}).map(c => option(c, c.replaceAll("_", " ")))); }
async function refresh() {
  state = await api("state"); approvals(); files(); schemas(); mappings(); queryOptions();
  $("database-label").textContent = state.database ? `${state.database.path} · read-only` : "Choose a database from your search results first.";
  $("schema").disabled = !state.database; $("suggest").disabled = !state.schema; $("ai").disabled = !state.schema || !state.ai.available; $("save").disabled = !state.schema;
  ["query", "enroll", "cloud-connect"].forEach(id => $(id).disabled = !state.saved);
  $("ai-info").textContent = state.ai.available ? `${state.ai.model} · ${state.ai.destination} · schema is sent only after approval` : "AI API not configured. Local suggestions and manual mapping work without an API key.";
  $("connection").textContent = state.cloud_connected ? "Connected to Munshi · Approve incoming queries here" : state.cloud_error || "Local setup · SQLite connector";
  $("events").replaceChildren(...state.events.slice(-8).reverse().map(e => { const row = el("div", undefined, "event"); row.append(el("b", e.action.replaceAll("_", " ") + " · " + e.outcome), el("div", e.time.slice(11,19) + " UTC", "muted")); return row; }));
  if (state.usage.length) $("usage").replaceChildren(...state.usage.map(u => el("p", `${u.model}: ${u.input_tokens ?? "unknown"} input / ${u.output_tokens ?? "unknown"} output tokens`, "small")));
}
$("scan").onclick = () => attempt(() => propose("scan", {folder:$("folder").value}));
$("resume").onclick = () => attempt(() => propose("resume"));
$("schema").onclick = () => attempt(() => propose("schema"));
$("suggest").onclick = () => attempt(() => propose("suggest"));
$("ai").onclick = () => attempt(() => propose("ai"));
$("save").onclick = () => attempt(() => propose("save", {mapping:editMapping}));
$("query-dataset").onchange = queryFields;
$("query").onclick = () => attempt(() => {
  const item = {column:$("query-field").value}, agg = $("query-aggregate").value; if (agg) item.agg = agg;
  return propose("query", {spec:{dataset:$("query-dataset").value, select:[item], limit:10}});
});
$("enroll").onclick = () => attempt(() => propose("enroll", {cloud:$("cloud").value, code:$("code").value}));
$("cloud-connect").onclick = () => attempt(() => propose("cloud"));
$("revoke").onclick = () => attempt(async () => output(await api("revoke", {})));
refresh().catch(e => error(e.message));
setInterval(() => { if (!busy) refresh().catch(e => error(e.message)); }, 1500);
