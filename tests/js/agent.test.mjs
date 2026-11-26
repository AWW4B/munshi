import { test } from "node:test";
import assert from "node:assert/strict";
import { SECURITY_WORDS, isSecurityText, routeIsSecurity, mustGuide, matchTier, nthOf, addToNumber, typingDelay, polarity, normalizeStep, asksAboutScreen } from "../../cloud/munshi_cloud/static/common/agentrules.js";
import { run, _internal } from "../../cloud/munshi_cloud/static/common/agentphone.js";

test("security controls are recognised by their English label and nothing ordinary is", () => {
  for (const label of ["Change PIN", "Set a PIN", "Invite", "Delete all my data", "Back up now", "Download everything", "Approve", "Log out", "Set a limit", "Show QR code", "Tables the AI may read", "Restore from backup"]) {
    assert.ok(isSecurityText(label), label);
  }
  for (const label of ["Save", "Add a row", "Delete", "Restore", "Archive this table", "Search customers", "Counted quantity", "Create table", "Shop name", "Spinning", "Shipping"]) {
    assert.ok(!isSecurityText(label), label);
  }
  assert.ok(SECURITY_WORDS.length > 20);
});

test("every control on the team and data pages is a guide step, and nothing else is forced", () => {
  assert.ok(routeIsSecurity("#/settings/team") && routeIsSecurity("data") && routeIsSecurity("#/data?x=1") && routeIsSecurity("settings/team/more"));
  assert.ok(!routeIsSecurity("settings/shop") && !routeIsSecurity("#/stock?tab=all") && !routeIsSecurity("database-not"));
  assert.equal(mustGuide({ op: "click", target: "Save" }, "settings/team"), true);
  assert.equal(mustGuide({ op: "click", target: "Save" }, "settings/shop"), false);
  assert.equal(mustGuide({ op: "click", target: "Change PIN" }, "stock"), true);
  assert.equal(mustGuide({ op: "type", target: "New PIN", value: "1234" }, "stock"), true);
  assert.equal(mustGuide({ op: "guide", target: "Anything" }, "stock"), true);
  assert.equal(mustGuide({ op: "go", page: "settings/team" }, "stock"), false);       // opening the page is allowed: pointing starts there
  assert.equal(mustGuide({ op: "open", target: "Team Traders" }, "customers"), false);   // a customer's name is data
});

test("yes and no in English, Roman Urdu and Urdu, the same words as the server", () => {
  const yes = ["haan", "Haan ji", "theek hai", "yes", "ہاں", "جی ہاں", "bilkul", "ji", "ok"];
  const no = ["nahin", "nahi", "no", "نہیں", "change", "ruko"];
  const neither = ["hai", "haan nahin", "sales today", "haan Ahmed ko 500 udhaar", ""];
  for (const x of yes) assert.equal(polarity(x), "yes", x);
  for (const x of no) assert.equal(polarity(x), "no", x);
  for (const x of neither) assert.equal(polarity(x), null, x);
});

test("a number is added to what a field already holds, in either digit script", () => {
  assert.equal(addToNumber("40", "10"), "50");
  assert.equal(addToNumber("۴۰", "10"), "50");
  assert.equal(addToNumber("2.5", "0.5"), "3");
  assert.equal(addToNumber("1,200", "800"), "2000");
  assert.equal(addToNumber("-3", "10"), "7");
  assert.equal(addToNumber("", "10"), "");
  assert.equal(addToNumber("abc", "10"), "");
});

test("typing is quick: about a second at most for one field, none when motion is reduced", () => {
  assert.equal(typingDelay(0), 0);
  assert.equal(typingDelay(5, true), 0);
  assert.ok(typingDelay(5) <= 90 && typingDelay(5) >= 8);
  for (const n of [1, 5, 12, 40, 200]) assert.ok(typingDelay(n) * n <= 1000 || typingDelay(n) === 8, String(n));
});

test("labels match exactly or by containing, and the nth match is chosen", () => {
  assert.equal(matchTier("Save", ["save"]), 2);
  assert.equal(matchTier("  Search   products ", ["Search"]), 1);
  assert.equal(matchTier("Cancel", ["Save", "محفوظ"]), 0);
  assert.equal(matchTier("محفوظ کریں", ["محفوظ کریں"]), 2);
  assert.equal(nthOf(["a", "b", "c"], 0), "a");
  assert.equal(nthOf(["a", "b", "c"], 2), "b");
  assert.equal(nthOf(["a", "b", "c"], -1), "c");
  assert.equal(nthOf([], -1), null);
  assert.equal(nthOf(["a"], 5), null);
});

test("old-style steps become the new ones, and a question about the screen is recognised", () => {
  assert.deepEqual(normalizeStep({ go: "stock" }), { op: "go", page: "stock" });
  assert.deepEqual(normalizeStep({ type: 40, into: "Counted quantity" }), { op: "type", target: "Counted quantity", value: "40" });
  assert.deepEqual(normalizeStep({ op: "click", target: "Save" }), { op: "click", target: "Save" });
  assert.ok(asksAboutScreen("yeh numbers kya hain") && asksAboutScreen("is graph ka matlab") && asksAboutScreen("what does this page show"));
  assert.ok(!asksAboutScreen("sales today") && !asksAboutScreen("kitna udhaar hai"));
});

// ------------------------------------------------------------------ the phone does it through the API

function fakeApi(tables, rows = {}) {
  const calls = [];
  const api = {
    calls,
    get: async (path) => {
      calls.push(["GET", path]);
      if (path.startsWith("/api/records?archived=1")) return { tables: tables.filter((t) => t.archived) };
      if (path.startsWith("/api/records?")) return { tables: tables.filter((t) => !t.archived) };
      if (path === "/api/records") return { tables: tables.filter((t) => !t.archived) };
      return tables.find((t) => path.endsWith(`/tables/${t.id}`));
    },
    post: async (path, body) => {
      calls.push(["POST", path, body]);
      if (path.endsWith("/rows/query")) return { rows: rows[path.split("/")[4]] ?? [], total: 0 };
      if (path === "/api/records/tables") return { id: "t9", label: body.label };
      return { ok: true };
    },
  };
  return api;
}

const MILK = { id: "t1", label: "Daily milk", columns: [{ id: "c1", label: "Litres", type: "number" }, { id: "c2", label: "Paid", type: "boolean" }, { id: "c3", label: "Day", type: "text" }] };
const stockData = (items, adjusted = []) => ({ stock: async () => ({ data: { items } }), adjustStock: async (...args) => { adjusted.push(args); return { ok: true }; } });

test("on the phone a stock count is set or added to through the API and the answer shows before and after", async () => {
  const adjusted = [];
  const data = stockData([{ id: 7, name: "Panadol", quantity: 100, unit: "box" }, { id: 8, name: "Panadol Extra", quantity: 5, unit: "box" }], adjusted);
  const set = await run({ name: "set_stock", item: "Panadol", number: 40 }, { api: fakeApi([]), data });
  assert.deepEqual(set, { status: "done", title: "Panadol", rows: [["Before", "100 box"], ["Now", "40 box"]] });
  assert.deepEqual(adjusted[0].slice(0, 2), [7, -60]);
  const add = await run({ name: "add_stock", item: "panadol", number: 10 }, { api: fakeApi([]), data });
  assert.equal(add.rows[1][1], "110 box");
  assert.deepEqual(adjusted[1].slice(0, 2), [7, 10]);
  const none = await run({ name: "set_stock", item: "Sugar", number: 4 }, { api: fakeApi([]), data });
  assert.deepEqual(none, { status: "problem", code: "no_product", name: "Sugar" });
  const many = await run({ name: "set_stock", item: "Pana", number: 4 }, { api: fakeApi([]), data });
  assert.equal(many.code, "many");
  assert.equal(adjusted.length, 2);                                                  // the misses changed nothing
});

test("on the phone a table is made and rows are added, edited and deleted through the records API", async () => {
  const api = fakeApi([MILK], { t1: [{ _id: 31, c1: 5, c2: false, c3: "Mon" }, { _id: 30, c1: 7, c2: true, c3: "Sun" }] });
  const created = await run({ name: "create_table", table: "Staff", columns: [{ label: "Name", type: "text", options: "" }, { label: "Status", type: "choice", options: "In, Out" }] }, { api, data: {} });
  assert.equal(created.status, "done");
  const make = api.calls.find((c) => c[1] === "/api/records/tables")[2];
  assert.equal(make.label, "Staff");
  assert.deepEqual(make.columns[1].choices, ["In", "Out"]);

  const added = await run({ name: "add_row", table: "daily milk", values: [{ column: "Litres", value: "12" }, { column: "Paid", value: "yes" }, { column: "Day", value: "Tue" }] }, { api, data: {} });
  assert.equal(added.status, "done");
  assert.deepEqual(api.calls.find((c) => c[1] === "/api/records/tables/t1/rows")[2], { values: { c1: 12, c2: true, c3: "Tue" } });

  const edited = await run({ name: "edit_row", table: "Daily milk", row: "2", values: [{ column: "Litres", value: "9" }] }, { api, data: {} });
  assert.equal(edited.status, "done");
  assert.deepEqual(api.calls.find((c) => c[1] === "/api/records/tables/t1/rows/30")[2], { values: { c1: 9, c2: true, c3: "Sun" } });   // the second row shown is the older one

  const deleted = await run({ name: "delete_row", table: "Daily milk", row: "Mon" }, { api, data: {} });
  assert.equal(deleted.status, "done");
  assert.ok(api.calls.some((c) => c[1] === "/api/records/tables/t1/rows/31/delete"));

  const wrong = await run({ name: "add_row", table: "Daily milk", values: [{ column: "Colour", value: "red" }] }, { api, data: {} });
  assert.deepEqual(wrong, { status: "problem", code: "no_column", name: "Colour" });
  const missing = await run({ name: "delete_row", table: "Nothing", row: "1" }, { api, data: {} });
  assert.equal(missing.code, "no_table");
});

test("columns are renamed and added, and tables archived and restored, on the phone", async () => {
  const api = fakeApi([MILK, { id: "t2", label: "Old", archived: true, columns: [] }]);
  assert.equal((await run({ name: "rename_column", table: "Daily milk", column: "Litres", new_name: "Quantity" }, { api, data: {} })).status, "done");
  assert.deepEqual(api.calls.at(-1), ["POST", "/api/records/tables/t1/change", { action: "rename_column", column_id: "c1", label: "Quantity" }]);
  assert.equal((await run({ name: "add_column", table: "Daily milk", column: "Notes", column_type: "text" }, { api, data: {} })).status, "done");
  assert.equal(api.calls.at(-1)[2].action, "add_column");
  assert.equal((await run({ name: "archive_table", table: "Daily milk" }, { api, data: {} })).status, "done");
  assert.equal(api.calls.at(-1)[1], "/api/records/tables/t1/archive");
  assert.equal((await run({ name: "restore_table", table: "Old" }, { api, data: {} })).status, "done");
  assert.equal(api.calls.at(-1)[1], "/api/records/tables/t2/restore");
});

test("things only the shop computer's screen does are handed over, and a server error is explained", async () => {
  assert.deepEqual(await run({ name: "open_page", page: "stock" }, { api: fakeApi([]), data: {} }), { status: "desktop", name: "open_page" });
  assert.equal((await run({ name: "guide", control: "Change PIN" }, { api: fakeApi([]), data: {} })).status, "desktop");
  const broken = { get: async () => { const e = new Error("no"); e.status = 501; throw e; }, post: async () => ({}) };
  assert.equal((await run({ name: "add_row", table: "X", values: [] }, { api: broken, data: {} })).code, "records_on_shop_computer");
  assert.deepEqual(_internal.valueFor({ type: "money" }, "1,200"), 1200);
});
