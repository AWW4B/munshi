// Customers (tenants): onboard a business, add its shops and people, hand over an enrollment code, suspend if needed.
import { h, icon, openDialog, confirmDialog, field, select, toast, fmtNumber, fmtDate, debounce, emptyState, copyText } from "/common/lib.js";
import { pageHead, loadInto, mono, meter, actionButton } from "/app/desktop/ui.js";

const statusTag = (s) => h("span", { class: `tag ${s === "active" ? "tag-ok" : "tag-owe"}` }, s === "active" ? "Active" : "Suspended");

export default async function customers(page, route, ctx) {
  const { data } = ctx;
  const panel = h("div");
  let tenants = [];
  let meta = { roles: ["owner", "accountant", "viewer"], min_password_length: 12 };
  let usage = new Map();

  page.replaceChildren(pageHead({ title: "Customers", subtitle: "Each customer is one business with its own shops, people and plan.",
    actions: h("button", { class: "btn btn-primary", type: "button", onclick: createTenant }, icon("plus", 18), "New customer") }), panel);
  await refresh();
  return;

  async function refresh() {
    await loadInto(panel, ctx, async () => { const [t, u] = await Promise.all([data.tenants(), data.usage()]); return { t, u }; }, ({ t, u }) => {
      tenants = t.tenants; meta = t; usage = new Map(u.map((x) => [x.tenant_id, x]));
      const body = h("div");
      const search = h("input", { class: "input search", type: "search", placeholder: "Search customers", "aria-label": "Search customers" });
      const paint = (q = "") => {
        const rows = tenants.filter((x) => x.name.toLowerCase().includes(q));
        body.replaceChildren(rows.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
          h("thead", null, h("tr", null, h("th", null, "Customer"), h("th", null, "Plan"), h("th", { class: "num" }, "Shops"), h("th", { class: "num" }, "People"), h("th", null, "Questions this month"), h("th", null, "Status"))),
          h("tbody", null, rows.map((x) => { const u = usage.get(x.id); const ratio = u && x.monthly_query_quota ? u.queries / x.monthly_query_quota : 0;
            return h("tr", { tabindex: 0, onclick: () => open(x), onkeydown: (e) => { if (e.key === "Enter") open(x); } },
              h("td", null, h("div", { class: "who" }, mono(x.name), h("div", { class: "cell-main" }, x.name))), h("td", null, x.plan), h("td", { class: "num" }, x.shops.length), h("td", { class: "num" }, x.users.length),
              h("td", { class: "limit-cell" }, meter(ratio, ratio > 1 ? "owe" : ratio > 0.8 ? "warn" : ""), h("small", { class: "faint num" }, `${fmtNumber(u?.queries ?? 0)} of ${fmtNumber(x.monthly_query_quota)}`)), h("td", null, statusTag(x.status))); })))) : emptyState({ icon: "customers", title: "No customers yet", body: "Create the first one to get a shop onboarded.", action: h("button", { class: "btn btn-primary", type: "button", onclick: createTenant }, "New customer") }));
      };
      search.addEventListener("input", debounce(() => paint(search.value.trim().toLowerCase()), 120));
      paint();
      return h("div", { class: "stack" }, h("div", { class: "toolbar" }, h("div", { class: "search-wrap" }, icon("search", 18), search)), body);
    });
  }

  function createTenant() {
    const name = h("input", { class: "input", maxlength: 120, autocomplete: "off" });
    const quota = h("input", { class: "input num", type: "number", min: 0, value: 1000 });
    let plan = "pilot";
    const dlg = openDialog({ title: "New customer", subtitle: "A business that will use Munshi.",
      body: h("div", { class: "stack" }, field({ label: "Business name", control: name }), h("div", { class: "field-row" }, field({ label: "Plan", control: select({ options: ["pilot", "basic", "pro"], value: plan, onChange: (v) => { plan = v; } }) }), field({ label: "Questions per month", control: quota }))),
      actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, "Cancel"), actionButton("Create customer", null, async () => {
        try { const t = await data.createTenant({ name: name.value.trim(), plan, monthly_query_quota: Number(quota.value) }); dlg.close(); toast("Customer created"); await refresh(); open({ ...t, shops: [], users: [] }); } catch (e) { toast(e.message, { tone: "error" }); } }, { variant: "primary" })] });
    setTimeout(() => name.focus(), 30);
  }

  async function open(x) {
    const host = h("div", { class: "stack-lg" });
    const dlg = openDialog({ variant: "drawer", title: x.name, subtitle: `${x.plan} plan · created ${fmtDate(new Date(x.created_at * 1000), true)}`, body: host });
    const paint = (t) => {
      const shops = h("ul", { class: "list" }, t.shops.length ? t.shops.map((s) => h("li", null, icon("shop", 18), h("span", { class: "grow" }, s.name), actionButton("Enrollment code", "key", async () => { const r = await data.enrollmentCode(s.id); codeBox.replaceChildren(h("div", null, h("div", { class: "muted" }, `For ${s.name}. Valid 24 hours, works once.`), h("code", null, r.code)), h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: () => copyText(r.code) }, icon("copy", 16), "Copy")); codeBox.hidden = false; }, { small: true }))) : [h("li", { class: "muted" }, "No shops yet.")]);
      const codeBox = h("div", { class: "enroll-code", hidden: true });
      const shopName = h("input", { class: "input", placeholder: "Shop name", maxlength: 120 });
      const users = h("ul", { class: "list" }, t.users.length ? t.users.map((u) => h("li", null, mono(u.username), h("div", { class: "grow" }, h("div", { class: "list-title" }, u.username), h("div", { class: "list-sub" }, u.role)), h("span", { class: `tag ${u.active ? "tag-ok" : ""}` }, u.active ? "Active" : "Disabled"), h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: async () => { await data.setUserActive(u.id, !u.active); await reload(); } }, u.active ? "Disable" : "Enable"))) : [h("li", { class: "muted" }, "No people yet.")]);
      const uName = h("input", { class: "input", placeholder: "Username", maxlength: 64, autocomplete: "off" });
      const uPass = h("input", { class: "input", type: "password", placeholder: `Password (${meta.min_password_length}+ characters)`, autocomplete: "new-password" });
      let role = meta.roles[0];
      host.replaceChildren(
        h("div", { class: "row" }, statusTag(t.status), actionButton(t.status === "active" ? "Suspend customer" : "Reactivate customer", t.status === "active" ? "lock" : "refresh", async () => {
          if (t.status === "active" && !(await confirmDialog({ title: `Suspend ${t.name}?`, message: "Their people are signed out and their shop computers disconnected until you reactivate them.", confirmLabel: "Suspend", danger: true }))) return;
          await data.setTenantStatus(t.id, t.status === "active" ? "suspended" : "active"); toast("Updated"); await reload(); await refresh(); }, { small: true })),
        h("div", null, h("h3", null, "Shops"), shops, codeBox, h("form", { class: "row", onsubmit: async (e) => { e.preventDefault(); if (!shopName.value.trim()) return; try { await data.createShop(t.id, shopName.value.trim()); await reload(); } catch (err) { toast(err.message, { tone: "error" }); } } }, shopName, h("button", { class: "btn btn-secondary", type: "submit" }, "Add shop"))),
        h("div", null, h("h3", null, "People"), users, h("form", { class: "stack", onsubmit: async (e) => { e.preventDefault(); try { await data.createUser(t.id, { username: uName.value.trim(), password: uPass.value, role }); toast("Person added"); await reload(); } catch (err) { toast(err.message, { tone: "error" }); } } },
          h("div", { class: "field-row" }, uName, uPass), h("div", { class: "row" }, select({ options: meta.roles, value: role, onChange: (v) => { role = v; } }), h("button", { class: "btn btn-secondary", type: "submit" }, "Add person")))));
    };
    async function reload() { const t = (await data.tenants()).tenants.find((z) => z.id === x.id); if (t) { Object.assign(x, t); paint(t); } }
    paint(x);
  }
}
