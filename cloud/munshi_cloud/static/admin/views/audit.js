// Audit: what staff did (append-only on the server) and how each AI request was answered. Never the owner's question or answer.
import { h, head, load, table, st, ms, num, stamp } from "/admin/console.js";
import { seg } from "/common/lib.js";

const LABELS = {
  login: "Signed in", "tenant.create": "Created customer", "tenant.status": "Changed customer status", "shop.create": "Added shop", "user.create": "Added person", "user.active": "Enabled or disabled a person",
  "agent.enrollment_code": "Issued enrollment code", "agent.enroll": "Shop computer enrolled", "agent.revoke": "Revoked shop computer", "support.update": "Updated a support message", "entitlement.set": "Set a feature override",
};
const detail = (e) => { try { return Object.entries(JSON.parse(e.detail)).map(([k, v]) => `${k.replaceAll("_", " ")}: ${v}`).join(", "); } catch { return ""; } };

let tab = "actions";
let only = "all";

export default async function audit(page, route, ctx) {
  const body = h("div");
  page.append(head("Audit", "Who did what, and how each question was answered.", seg([{ id: "actions", label: "Staff actions" }, { id: "ai", label: "AI requests" }], tab, (id) => { tab = id; paint(); }).el), body);
  paint();

  function paint() {
    if (tab === "actions") return load(body, () => ctx.api.get("/api/admin/audit"), (entries) => h("div", { class: "cx-stack" }, h("p", { class: "cx-hint" }, "Entries cannot be edited or deleted."),
      table([{ label: "When", render: (e) => stamp(e.created_at, true) }, { label: "What", render: (e) => LABELS[e.action] ?? e.action }, { label: "Details", wrap: true, render: detail }], entries, { empty: "Nothing recorded yet." })));
    load(body, () => ctx.api.get(`/api/admin/requests?status=${only === "problems" ? "problems" : "all"}`), ({ requests }) => h("div", { class: "cx-stack" },
      seg([{ id: "all", label: "All" }, { id: "problems", label: "Problems only" }], only, (id) => { only = id; paint(); }).el,
      table([{ label: "When", render: (r) => stamp(r.created_at, true) }, { label: "Customer", key: "tenant" }, { label: "Answered by", render: (r) => r.route ?? "-" },
        { label: "Status", render: (r) => st(r.status, ["error", "offline"].includes(r.status) ? "bad" : r.status === "ok" ? "ok" : "") }, { label: "Model", render: (r) => r.model ?? "-" },
        { label: "Tokens", num: true, render: (r) => num((r.input_tokens ?? 0) + (r.output_tokens ?? 0)) }, { label: "Time", num: true, render: (r) => ms(r.total_ms) }, { label: "Error", wrap: true, render: (r) => r.error ?? "" }], requests,
      { empty: only === "problems" ? "No problems. Every recent question was answered." : "No AI requests yet." })));
  }
}
