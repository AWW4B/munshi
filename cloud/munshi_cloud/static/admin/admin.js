// Systoso staff dashboard: tenants, shops, users, enrollment codes, agents, usage and audit.
import { createApi, el, tokenStore } from "/common/common.js";

const $ = (id) => document.getElementById(id);
const token = tokenStore(sessionStorage, "munshi.admin.token");
const api = createApi(token, () => show(false));

function button(label, onClick) {
  const b = el("button", label, { type: "button", className: "link" });
  b.addEventListener("click", async () => { try { await onClick(); } catch (e) { notice(e.message, true); } });
  return b;
}
function notice(text, isError = false) { $("notice").textContent = text; $("notice").className = isError ? "error" : "muted"; }
function when(ts) { return ts ? new Date(ts * 1000).toLocaleString() : "never"; }
function show(loggedIn) { $("login-view").hidden = loggedIn; $("admin-view").hidden = !loggedIn; $("logout").hidden = !loggedIn; }
function rows(target, items, cells) {
  $(target).replaceChildren(...items.map((item) => {
    const tr = el("tr");
    cells(item).forEach((v) => tr.append(v instanceof Node ? v : el("td", String(v ?? "-"))));
    return tr;
  }));
}
function inlineForm(fields, submitLabel, onSubmit) {
  const form = el("form", undefined, { className: "row" });
  form.append(...fields, el("button", submitLabel, { type: "submit", className: "primary" }));
  form.addEventListener("submit", async (e) => { e.preventDefault(); try { await onSubmit(); await refreshTenants(); } catch (err) { notice(err.message, true); } });
  return form;
}

function tenantCard(t, meta) {
  const box = el("div", undefined, { className: "card" });
  box.append(el("h3", `${t.name} (${t.plan}, ${t.status})`));
  box.append(button(t.status === "active" ? "Suspend" : "Reactivate", async () => {
    await api(`/api/admin/tenants/${t.id}/status`, { status: t.status === "active" ? "suspended" : "active" });
    await refreshTenants();
  }));

  const shops = el("ul");
  t.shops.forEach((s) => {
    const li = el("li", `${s.name} `);
    li.append(button("Enrollment code", async () => {
      const { code } = await api(`/api/admin/shops/${s.id}/enrollment-code`, {});
      notice(`Enrollment code for ${s.name}: ${code} (valid 24 hours, single use)`);
    }));
    shops.append(li);
  });
  const shopName = el("input", undefined, { placeholder: "New shop name", required: true, maxLength: 120 });
  box.append(el("p", "Shops"), shops, inlineForm([shopName], "Add shop", () => api(`/api/admin/tenants/${t.id}/shops`, { name: shopName.value })));

  const users = el("ul");
  t.users.forEach((u) => {
    const li = el("li", `${u.username} · ${u.role} · ${u.active ? "active" : "disabled"} `);
    li.append(button(u.active ? "Disable" : "Enable", async () => { await api(`/api/admin/users/${u.id}/active`, { active: !u.active }); await refreshTenants(); }));
    users.append(li);
  });
  const username = el("input", undefined, { placeholder: "Username", required: true, maxLength: 64 });
  const password = el("input", undefined, { placeholder: `Initial password (${meta.min_password_length}+)`, type: "password", required: true, minLength: meta.min_password_length, autocomplete: "new-password" });
  const role = el("select");
  meta.roles.forEach((r) => role.append(el("option", r)));
  box.append(el("p", "Users"), users,
    inlineForm([username, password, role], "Add user", () => api(`/api/admin/tenants/${t.id}/users`, { username: username.value, password: password.value, role: role.value })));
  return box;
}

async function refreshTenants() {
  const [data, usage, audit] = await Promise.all([api("/api/admin/tenants"), api("/api/admin/usage"), api("/api/admin/audit")]);
  $("tenants").replaceChildren(...data.tenants.map((t) => tenantCard(t, data)));
  rows("usage", usage, (u) => [u.name, u.plan, u.monthly_query_quota, u.queries, u.failed ?? 0, u.llm_queries ?? 0, u.avg_ms]);
  rows("audit", audit, (a) => [when(a.created_at), a.action, a.detail]);
  await refreshAgents();
}

async function refreshAgents() {
  const agents = await api("/api/admin/agents");
  rows("agents", agents, (a) => {
    const actions = el("td");
    actions.append(
      button("Rotate token", async () => { await api(`/api/admin/agents/${a.id}/rotate`, {}); notice("Token rotated."); }),
      el("span", " · "),
      button("Revoke", async () => {
        if (confirm(`Revoke the agent for ${a.shop_name}? It will need re-enrollment.`)) { await api(`/api/admin/agents/${a.id}/revoke`, {}); await refreshAgents(); }
      }),
    );
    return [a.tenant_name, a.shop_name, a.status, a.connected ? "yes" : "no", a.version, when(a.last_seen), actions];
  });
}

$("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  try {
    const data = await api("/api/auth/login", { username: form.get("username"), password: form.get("password") });
    if (data.user.role !== "staff") { $("login-error").textContent = "This page is for Systoso staff."; return; }
    token.set(data.token);
    show(true);
    await refreshTenants();
  } catch (error) { $("login-error").textContent = error.message; }
});

$("tenant-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  try {
    await api("/api/admin/tenants", { name: form.get("name"), plan: form.get("plan"), monthly_query_quota: Number(form.get("quota")) });
    event.target.reset();
    await refreshTenants();
  } catch (error) { notice(error.message, true); }
});

$("logout").addEventListener("click", async () => { try { await api("/api/auth/logout", {}); } catch { /* ignore */ } token.set(null); show(false); });

if (token.get()) { show(true); refreshTenants().catch(() => show(false)); } else { show(false); }
// Only agent status changes on its own; everything else refreshes after the staff member's actions.
setInterval(() => { if (token.get() && !document.hidden) refreshAgents().catch(() => {}); }, 30000);
