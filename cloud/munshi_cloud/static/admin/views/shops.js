// Shops: each customer (a business) with its shops, people, shop computers, phones and feature overrides. Create, suspend, hand over an enrollment code.
import { h, head, load, table, kv, st, num, stamp } from "/admin/console.js";
import { openDialog, confirmDialog, field, toast, setBusy, copyText, ago } from "/common/lib.js";

const failed = (e) => toast(e.message, { tone: "error" });
const button = (label, onclick, cls = "btn-secondary btn-sm") => h("button", { class: `btn ${cls}`, type: "button", onclick }, label);

export default async function shops(page, route, ctx) {
  const { api } = ctx;
  const body = h("div");
  page.append(head("Shops", "Each customer is one business with its shops, people and plan.", button("New shop", newCustomer, "btn-primary")), body);
  refresh();

  function refresh() {
    load(body, async () => { const [t, u] = await Promise.all([api.get("/api/admin/tenants"), api.get("/api/admin/usage")]); return { t, u }; }, ({ t, u }) => {
      const used = new Map(u.map((x) => [x.tenant_id, x.queries]));
      return table([{ label: "Customer", key: "name" }, { label: "Plan", key: "plan" }, { label: "Shops", num: true, render: (x) => x.shops.length }, { label: "People", num: true, render: (x) => x.users.length },
        { label: "Questions this month", num: true, render: (x) => `${num(used.get(x.id) ?? 0)} of ${num(x.monthly_query_quota)}` }, { label: "Status", render: (x) => st(x.status === "active" ? "Active" : "Suspended", x.status === "active" ? "ok" : "bad") }],
      t.tenants, { onRow: (x) => detail(x.id, t), empty: "No customers yet. Choose New shop to onboard the first one." });
    });
  }

  function newCustomer() {
    const name = h("input", { class: "input", maxlength: 120, autocomplete: "off" });
    const plan = h("select", { class: "select" }, ["pilot", "basic", "pro"].map((p) => h("option", { value: p }, p)));
    const quota = h("input", { class: "input", type: "number", min: 0, value: 1000 });
    const go = h("button", { class: "btn btn-primary", type: "button", onclick: async () => {
      setBusy(go, true);
      try { const t = await api.post("/api/admin/tenants", { name: name.value.trim(), plan: plan.value, monthly_query_quota: Number(quota.value) }); dlg.close(); toast("Customer created"); refresh(); detail(t.id); } catch (e) { failed(e); } finally { setBusy(go, false); }
    } }, "Create customer");
    const dlg = openDialog({ title: "New shop", subtitle: "A business that will use Munshi. Add its first shop and owner next.",
      body: h("div", { class: "cx-stack" }, field({ label: "Business name", control: name }), h("div", { class: "field-row" }, field({ label: "Plan", control: plan }), field({ label: "Questions per month", control: quota }))),
      actions: [button("Cancel", () => dlg.close()), go] });
    name.focus();
  }

  async function detail(id) {
    const host = h("div", { class: "cx-detail" });
    openDialog({ variant: "drawer", wide: true, title: "Customer", body: host });
    const paint = async () => {
      const [{ tenants, roles, min_password_length: minPass }, agents, devices, ent] = await Promise.all([api.get("/api/admin/tenants"), api.get("/api/admin/agents"), api.get(`/api/admin/tenants/${id}/devices`), api.get(`/api/admin/tenants/${id}/entitlements`)]);
      const t = tenants.find((x) => x.id === id);
      if (!t) return host.replaceChildren(h("p", { class: "tbl-empty" }, "This customer no longer exists."));
      const code = h("div", { class: "enroll", hidden: true });
      const sName = h("input", { class: "input", placeholder: "Shop name", maxlength: 120, "aria-label": "New shop name" });
      const uName = h("input", { class: "input", placeholder: "Username", maxlength: 64, autocomplete: "off", "aria-label": "New person's username" });
      const uPass = h("input", { class: "input", type: "password", placeholder: `Password (${minPass}+ characters)`, autocomplete: "new-password", "aria-label": "New person's password" });
      const uRole = h("select", { class: "select", "aria-label": "Role" }, roles.map((r) => h("option", { value: r }, r)));
      const act = (fn, done) => async () => { try { await fn(); if (done) toast(done); await paint(); } catch (e) { failed(e); } };
      const mine = agents.filter((a) => a.tenant_id === id);
      const feature = h("select", { class: "select", "aria-label": "Feature" }, ent.features.map((f) => h("option", { value: f }, f.replaceAll("_", " "))));
      const effect = h("select", { class: "select", "aria-label": "Effect" }, ["deny", "allow"].map((f) => h("option", { value: f }, f)));
      const reason = h("input", { class: "input", placeholder: "Reason (recorded)", maxlength: 200, "aria-label": "Reason" });
      host.replaceChildren(
        h("div", { class: "cx-row" }, h("h2", { class: "grow" }, t.name), st(t.status === "active" ? "Active" : "Suspended", t.status === "active" ? "ok" : "bad"),
          button(t.status === "active" ? "Suspend" : "Reactivate", async () => {
            if (t.status === "active" && !(await confirmDialog({ title: `Suspend ${t.name}?`, message: "Their shop computers are refused at the AI service until you reactivate them.", confirmLabel: "Suspend", danger: true }))) return;
            await act(() => api.post(`/api/admin/tenants/${id}/status`, { status: t.status === "active" ? "suspended" : "active" }), "Updated")(); refresh();
          }, t.status === "active" ? "btn-danger btn-sm" : "btn-secondary btn-sm")),
        kv([["Plan", t.plan], ["Questions per month", num(t.monthly_query_quota)], ["Created", stamp(t.created_at)]]),

        h("h3", null, "Shops"),
        table([{ label: "Shop", key: "name" }, { label: "", num: true, render: (s) => button("Enrollment code", async () => {
          try { const r = await api.post(`/api/admin/shops/${s.id}/enrollment-code`, {}); code.replaceChildren(h("span", null, `For ${s.name}, works once, valid ${r.expires_in_hours} hours: `), h("b", null, r.code), " ", button("Copy", () => copyText(r.code), "btn-quiet btn-sm")); code.hidden = false; } catch (e) { failed(e); }
        }) }], t.shops, { empty: "No shops yet." }), code,
        h("form", { class: "cx-form", onsubmit: (e) => { e.preventDefault(); if (sName.value.trim()) act(() => api.post(`/api/admin/tenants/${id}/shops`, { name: sName.value.trim() }), "Shop added")(); } }, sName, h("button", { class: "btn btn-secondary", type: "submit" }, "Add shop")),

        h("h3", null, "People"),
        table([{ label: "Username", key: "username" }, { label: "Role", key: "role" }, { label: "Status", render: (u) => st(u.active ? "Active" : "Disabled", u.active ? "ok" : "") },
          { label: "", num: true, render: (u) => button(u.active ? "Disable" : "Enable", act(() => api.post(`/api/admin/users/${u.id}/active`, { active: !u.active }))) }], t.users, { empty: "No people yet." }),
        h("form", { class: "cx-form", onsubmit: (e) => { e.preventDefault(); act(() => api.post(`/api/admin/tenants/${id}/users`, { username: uName.value.trim(), password: uPass.value, role: uRole.value }), "Person added")(); } },
          uName, uPass, uRole, h("button", { class: "btn btn-secondary", type: "submit" }, "Add person")),

        h("h3", null, "Shop computers"),
        table([{ label: "Shop", key: "shop_name" }, { label: "Status", render: (a) => (a.status === "revoked" ? st("Revoked", "bad") : st(a.connected ? "Online" : "Offline", a.connected ? "ok" : "warn")) }, { label: "Version", render: (a) => a.version ?? "-" },
          { label: "Last seen", render: (a) => (a.last_seen ? ago(a.last_seen) : "never") },
          { label: "", num: true, render: (a) => a.status === "revoked" ? "" : button("Revoke", async () => { if (await confirmDialog({ title: `Revoke ${a.shop_name}?`, message: "The computer is refused from its next call and must be enrolled again with a new code.", confirmLabel: "Revoke", danger: true })) await act(() => api.post(`/api/admin/agents/${a.id}/revoke`, {}), "Revoked")(); }, "btn-danger btn-sm") }], mine, { empty: "No shop computer is linked yet." }),

        h("h3", null, "Phones and other devices"),
        table([{ label: "Device", render: (d) => d.label || d.kind }, { label: "Platform", render: (d) => d.platform ?? "-" }, { label: "Status", render: (d) => st(d.status, d.status === "active" ? "ok" : d.status === "suspended" ? "warn" : "bad") }, { label: "Last seen", render: (d) => (d.last_seen_at ? ago(d.last_seen_at) : "never") },
          { label: "", num: true, render: (d) => d.status === "revoked" ? "" : h("span", { class: "cx-row" },
            d.status === "suspended" ? button("Resume", act(() => api.post(`/api/admin/devices/${d.id}/resume`, { reason: "resumed from staff console" }), "Resumed")) : button("Suspend", act(() => api.post(`/api/admin/devices/${d.id}/suspend`, { reason: "suspended from staff console" }), "Suspended")),
            button("Revoke", async () => { if (await confirmDialog({ title: `Revoke ${d.label || d.kind}?`, message: "This device is signed out for good.", confirmLabel: "Revoke", danger: true })) await act(() => api.post(`/api/admin/devices/${d.id}/revoke`, { reason: "revoked from staff console" }), "Revoked")(); }, "btn-danger btn-sm")) }], devices.items, { empty: "No devices linked." }),

        h("h3", null, "Features"),
        table([{ label: "Feature", render: (f) => f[0].replaceAll("_", " ") }, { label: "Now", render: (f) => st(f[1] ? "On" : "Off", f[1] ? "ok" : "bad") }, { label: "Why", render: (f) => ent.effective.reasons[f[0]] ?? "" }], Object.entries(ent.effective.features)),
        ent.overrides.length ? table([{ label: "Override", render: (o) => `${o.feature.replaceAll("_", " ")}: ${o.effect}` }, { label: "Reason", wrap: true, key: "reason" }, { label: "", num: true, render: (o) => button("Remove", act(() => api.post(`/api/admin/tenants/${id}/entitlements/${o.id}/delete`, {}), "Removed")) }], ent.overrides) : null,
        h("form", { class: "cx-form", onsubmit: (e) => { e.preventDefault(); act(() => api.post(`/api/admin/tenants/${id}/entitlements`, { feature: feature.value, effect: effect.value, reason: reason.value.trim() }), "Override saved")(); } },
          feature, effect, reason, h("button", { class: "btn btn-secondary", type: "submit" }, "Add override")));
    };
    try { await paint(); } catch (e) { host.replaceChildren(h("p", { class: "tbl-empty" }, e.message)); }
  }
}
