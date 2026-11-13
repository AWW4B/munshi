import { h, icon, head, section, card, load, table, statusTag, num, stamp } from "../ui.js";
import { tabs, go, field, openDialog, confirmDialog, toast, setBusy } from "/common/lib.js";

const TABS = [{ id: "settings", label: "Settings" }, { id: "developers", label: "Developers" }, { id: "audit", label: "Audit log" }, { id: "config", label: "AI configuration" }];

export default async function admin(page, route, ctx) {
  const view = TABS.some((t) => t.id === route.segments[1]) ? route.segments[1] : "settings";
  const body = h("div", { class: "dev-section" });
  const bar = tabs(TABS, view, (id) => go(`admin/${id}`));
  page.append(head({ title: "Admin", subtitle: "Administrators only. Every change here is recorded in the audit log." }), bar.el, body);
  await ({ settings, developers, audit, config }[view])(body, ctx);
}

const MODES = { full: "Keep full text. Developers can read it, admins only with a recorded reason.", redacted: "Keep redacted text only. Raw text is never stored (recommended).", none: "Keep no question or answer text. Only metadata and numbers." };

async function settings(body, ctx) {
  await load(body, () => ctx.api.get("/api/dev/settings"), (s) => {
    const note = h("p", { class: "dev-note" }, MODES[s.log_content]);
    const mode = h("div", { class: "select-wrap" }, h("select", { class: "select", id: "mode", onchange: () => (note.textContent = MODES[mode.firstChild.value]) },
      Object.keys(MODES).map((k) => h("option", { value: k, selected: k === s.log_content }, { full: "Full text", redacted: "Redacted text", none: "No text" }[k]))), icon("chevron-down", 16));
    const days = h("input", { class: "input", id: "days", type: "number", min: 1, max: 365, value: s.retention_days });
    const save = h("button", { class: "btn btn-primary", type: "button", onclick: async () => {
      setBusy(save, true);
      try { await ctx.api.post("/api/dev/settings", { log_content: mode.firstChild.value, retention_days: Number(days.value) }); toast("Saved. The change applies to new requests at once."); } catch (e) { toast(e.message, { tone: "error" }); } finally { setBusy(save, false); }
    } }, "Save");
    return h("div", { class: "stack" },
      h("p", { class: "muted" }, "These override the server's environment variables and survive restarts. Switching to a stricter mode does not erase text already stored; retention removes it with age."),
      field({ label: "What the request log keeps", control: mode }), note,
      field({ label: "Keep request logs for (days)", hint: "1 to 365. Older logs are purged.", control: days }), save,
      h("p", { class: "faint" }, `Memory is kept for ${s.memory_retention_days} days when unused (set by MUNSHI_PRIVACY_MEMORY_RETENTION_DAYS).`));
  });
}

async function developers(body, ctx) {
  async function refresh() {
    await load(body, () => ctx.api.get("/api/dev/users"), ({ items, roles }) => {
      const add = h("button", { class: "btn btn-primary btn-sm", type: "button", onclick: () => create(roles, ctx, refresh) }, icon("key", 16), "Add developer");
      return h("div", null, h("div", { class: "dev-filters" }, add), table([
        { label: "Username", key: "username" }, { label: "Role", render: (r) => r.role.replace("dev_", "") }, { label: "Status", render: (r) => statusTag(r.active ? "ok" : "offline") },
        { label: "Last sign-in", render: (r) => stamp(r.last_login, false) }, { label: "Created", render: (r) => stamp(r.created_at, false) },
        { label: "", render: (r) => (r.id === ctx.me.id ? h("span", { class: "faint" }, "you") : h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: async () => {
          if (r.active && !(await confirmDialog({ title: `Deactivate ${r.username}?`, message: "They are signed out at once and cannot sign in again until reactivated.", confirmLabel: "Deactivate", danger: true }))) return;
          try { await ctx.api.post(`/api/dev/users/${encodeURIComponent(r.id)}/active`, { active: !r.active }); refresh(); } catch (e) { toast(e.message, { tone: "error" }); }
        } }, r.active ? "Deactivate" : "Reactivate")) }], items));
    });
  }
  await refresh();
}

function create(roles, ctx, done) {
  const username = h("input", { class: "input", id: "nu", autocomplete: "off", maxlength: 64 });
  const password = h("input", { class: "input", id: "np", type: "password", autocomplete: "new-password", maxlength: 256 });
  const role = h("select", { class: "select", id: "nr" }, roles.map((r) => h("option", { value: r, selected: r === "dev_viewer" }, r.replace("dev_", ""))));
  const error = h("p", { class: "field-error", hidden: true });
  const save = h("button", { class: "btn btn-primary", type: "button", onclick: async () => {
    error.hidden = true;
    setBusy(save, true);
    try { await ctx.api.post("/api/dev/users", { username: username.value.trim(), password: password.value, role: role.value }); dialog.close(); toast("Developer added."); done(); } catch (e) { error.textContent = e.message; error.hidden = false; } finally { setBusy(save, false); }
  } }, "Add");
  const dialog = openDialog({ title: "Add developer", subtitle: "Viewers see numbers only. Analysts also see redacted text. Admins can manage everything and reveal raw text with a reason.",
    body: h("div", { class: "stack" }, field({ label: "Username", control: username }), field({ label: "Password", hint: "At least 12 characters. Share it through a password manager, not chat.", control: password }), field({ label: "Role", control: h("div", { class: "select-wrap" }, role, icon("chevron-down", 16)) }), error),
    actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dialog.close() }, "Cancel"), save] });
  username.focus();
}

async function audit(body, ctx) {
  await load(body, () => ctx.api.get("/api/dev/audit"), ({ items }) => h("div", null,
    h("p", { class: "dev-note" }, "Append-only: the database refuses edits and deletes of these rows. Shows the newest 200."),
    table([{ label: "When", render: (r) => stamp(r.created_at) }, { label: "Who", key: "actor" }, { label: "Action", mono: true, key: "action" }, { label: "Target", wrap: true, render: (r) => r.target || "-" },
      { label: "Reason", wrap: true, render: (r) => r.reason || "-" }, { label: "From", mono: true, render: (r) => r.ip || "-" }], items)));
}

async function config(body, ctx) {
  await load(body, () => ctx.api.get("/api/dev/config"), (c) => {
    const model = (name, m) => ({ name, provider: m.provider, model: m.model || "-", detail: m.region || m.voice || m.routes || (m.temperature != null ? `temp ${m.temperature}` : ""), credentials: m.credentials });
    const rows = ["primary", "memory_manager", "compaction", "stt", "tts"].map((k) => model(k, c[k]));
    return h("div", null,
      h("p", { class: "dev-note" }, "Read-only view of what the running server uses. Change it with environment variables (see .env.example) and restart. API keys are never shown."),
      table([{ label: "Component", key: "name" }, { label: "Provider", key: "provider" }, { label: "Model", mono: true, key: "model" }, { label: "Detail", key: "detail" }, { label: "Credentials", render: (r) => statusTag(r.credentials === "configured" ? "ok" : "error") }], rows),
      h("div", { class: "dev-section dev-grid" },
        card("Confidence thresholds", table([{ label: "Setting", key: "k" }, { label: "Value", key: "v" }], Object.entries(c.policy).map(([k, v]) => ({ k, v: String(v) })))),
        card("Memory and compaction", table([{ label: "Setting", key: "k" }, { label: "Value", key: "v" }], Object.entries(c.memory).map(([k, v]) => ({ k, v: String(v) }))))),
      h("p", { class: "faint" }, `Languages: ${c.languages.join(", ")} · default ${c.default_language}`));
  });
}
