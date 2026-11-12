// Audit log: every staff action, newest first. Append-only on the server, so it can be trusted.
import { h, icon, ago, toCsv, downloadText, emptyState, seg } from "/common/lib.js";
import { pageHead, loadInto } from "/app/desktop/ui.js";

const LABELS = {
  login: "Signed in", "tenant.create": "Created customer", "tenant.status": "Changed customer status", "shop.create": "Added shop",
  "user.create": "Added person", "user.active": "Enabled or disabled a person", "agent.enrollment_code": "Issued enrollment code",
  "agent.enroll": "Shop computer enrolled", "agent.revoke": "Revoked shop computer", "agent.rotate_token": "Rotated token",
};

const describe = (entry) => {
  let detail = {};
  try { detail = JSON.parse(entry.detail); } catch { /* keep empty */ }
  return Object.entries(detail).map(([k, v]) => `${k.replaceAll("_", " ")}: ${v}`).join(" · ");
};

export default async function audit(page, route, ctx) {
  const body = h("div");
  page.replaceChildren(pageHead({ title: "Audit log", subtitle: "Who did what. Entries cannot be edited or deleted." }), body);
  await loadInto(body, ctx, () => ctx.data.audit(), (entries) => {
    let filter = "all";
    const table = h("div");
    const kinds = [...new Set(entries.map((e) => e.action.split(".")[0]))];
    const paint = () => {
      const rows = entries.filter((e) => filter === "all" || e.action.split(".")[0] === filter);
      table.replaceChildren(rows.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" },
        h("thead", null, h("tr", null, h("th", null, "When"), h("th", null, "What"), h("th", null, "Details"))),
        h("tbody", null, rows.map((e) => h("tr", null, h("td", { class: "muted nowrap" }, ago(e.created_at)), h("td", { class: "cell-main" }, LABELS[e.action] ?? e.action), h("td", { class: "muted" }, describe(e))))))) : emptyState({ icon: "list", title: "Nothing here", body: "Actions appear as soon as they happen." }));
    };
    paint();
    return h("div", { class: "stack" },
      h("div", { class: "toolbar" }, seg([{ id: "all", label: "Everything" }, ...kinds.map((k) => ({ id: k, label: k[0].toUpperCase() + k.slice(1) }))], "all", (id) => { filter = id; paint(); }).el,
        h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => downloadText("munshi-audit.csv", toCsv(["When", "Action", "Details"], entries.map((e) => [new Date(e.created_at * 1000).toISOString(), e.action, describe(e)]))) }, icon("download", 16), "Export")),
      table);
  });
}
