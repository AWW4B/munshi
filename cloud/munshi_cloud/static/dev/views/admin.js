// Admin: developer accounts, what is stored about requests, the AI configuration (never a credential) and the audit log.
import { h, head, section, load, table, kv, st, stamp } from "/admin/console.js";
import { toast, setBusy, field, confirmDialog } from "/common/lib.js";

export default async function admin(page, route, ctx) {
  const body = h("div", { class: "cx-body" });
  page.append(head("Admin", "Developer accounts, privacy settings, configuration and the audit log."), body);
  const failed = (e) => toast(e.message, { tone: "error" });

  const usersHost = h("div"), settingsHost = h("div"), configHost = h("div"), auditHost = h("div");
  body.append(section("Developers", usersHost), section("Privacy and retention", settingsHost), section("AI configuration", configHost, "Which parts are configured. Keys are never shown."), section("Audit log", auditHost, "Append-only: entries cannot be changed or deleted."));

  const users = () => load(usersHost, () => ctx.api.get("/api/dev/users"), ({ items, roles }) => {
    const name = h("input", { class: "input", id: "nu", autocomplete: "off", maxlength: 64 }), pass = h("input", { class: "input", id: "np", type: "password", autocomplete: "new-password" });
    const role = h("select", { class: "select", id: "nr" }, roles.map((r) => h("option", { value: r, selected: r === "dev_viewer" }, r.replace("dev_", ""))));
    const add = h("button", { class: "btn btn-primary", type: "submit" }, "Add developer");
    const form = h("form", { class: "cx-form", onsubmit: async (e) => {
      e.preventDefault(); setBusy(add, true);
      try { await ctx.api.post("/api/dev/users", { username: name.value.trim(), password: pass.value, role: role.value }); toast("Developer added"); users(); audit(); } catch (err) { failed(err); } finally { setBusy(add, false); }
    } }, field({ label: "Username", control: name, id: "nu" }), field({ label: "Password (12+ characters)", control: pass, id: "np" }), field({ label: "Role", control: role, id: "nr" }), add);
    return h("div", { class: "cx-stack" }, table([{ label: "Username", key: "username" }, { label: "Role", render: (u) => u.role.replace("dev_", "") }, { label: "Status", render: (u) => st(u.active ? "Active" : "Disabled", u.active ? "ok" : "") },
      { label: "Last sign-in", render: (u) => stamp(u.last_login) }, { label: "", num: true, render: (u) => u.id === ctx.me.id ? "You" : h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: async () => {
        if (u.active && !(await confirmDialog({ title: `Disable ${u.username}?`, message: "They are signed out and cannot log in until you enable them again.", confirmLabel: "Disable", danger: true }))) return;
        try { await ctx.api.post(`/api/dev/users/${u.id}/active`, { active: !u.active }); users(); audit(); } catch (err) { failed(err); }
      } }, u.active ? "Disable" : "Enable") }], items), form);
  });

  const settings = () => load(settingsHost, () => ctx.api.get("/api/dev/settings"), (s) => {
    const mode = h("select", { class: "select", id: "lc" }, [["redacted", "Redacted: raw text is never stored"], ["full", "Full: raw text stored, encrypted"], ["none", "None: no text stored"]].map(([v, l]) => h("option", { value: v, selected: v === s.log_content }, l)));
    const days = h("input", { class: "input", id: "rd", type: "number", min: 1, max: 365, value: s.retention_days });
    const save = h("button", { class: "btn btn-primary", type: "submit" }, "Save settings");
    return h("div", { class: "cx-stack" }, h("form", { class: "cx-form", onsubmit: async (e) => {
      e.preventDefault(); setBusy(save, true);
      try { await ctx.api.post("/api/dev/settings", { log_content: mode.value, retention_days: Number(days.value) }); toast("Settings saved"); settings(); audit(); } catch (err) { failed(err); } finally { setBusy(save, false); }
    } }, field({ label: "What is kept of each request", control: mode, id: "lc" }), field({ label: "Keep requests for (days)", control: days, id: "rd" }), save),
    kv([["Memory kept for", `${s.memory_retention_days} days`]]));
  });

  const config = () => load(configHost, () => ctx.api.get("/api/dev/config"), (c) => table([{ label: "Part", key: "name" }, { label: "Provider", render: (r) => r.provider ?? "" }, { label: "Model", render: (r) => r.model ?? "" },
    { label: "Settings", wrap: true, render: (r) => Object.entries(r).filter(([k, v]) => !["name", "provider", "model"].includes(k) && v != null && v !== "" && typeof v !== "object").map(([k, v]) => `${k.replaceAll("_", " ")}: ${v}`).join(", ") }],
  Object.entries(c).filter(([, v]) => v && typeof v === "object" && !Array.isArray(v)).map(([name, v]) => ({ name, ...v }))));

  const audit = () => load(auditHost, () => ctx.api.get("/api/dev/audit"), ({ items }) => table([{ label: "When", render: (a) => stamp(a.created_at, true) }, { label: "Who", key: "actor" }, { label: "Action", key: "action" },
    { label: "Target", wrap: true, render: (a) => a.target ?? "" }, { label: "Reason", wrap: true, render: (a) => a.reason ?? "" }, { label: "From", mono: true, render: (a) => a.ip ?? "" }], items, { empty: "Nothing recorded." }));

  users(); settings(); config(); audit();
}
