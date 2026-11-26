// AI access: the assistant is off for every shop until an admin approves it. Requests wait here; approving turns it on without the shop reinstalling
// anything, and revoking turns it off again. Staff can read the page; only admins can decide. Every decision is written to the audit log.
import { h, head, section, load, table, st, stamp } from "/admin/console.js";
import { openDialog, confirmDialog, field, toast, setBusy } from "/common/lib.js";

const failed = (e) => toast(e.message, { tone: "error" });
const button = (label, onclick, cls = "btn-secondary btn-sm") => h("button", { class: `btn ${cls}`, type: "button", onclick }, label);

export default async function access(page, route, ctx) {
  const { api } = ctx, admin = ctx.me.role === "admin";
  const body = h("div", { class: "cx-body" });
  page.append(head("AI access", "Shops ask for the assistant here. Approving turns on typing and voice for the whole customer."), body);
  refresh();

  const act = (fn, done) => async (event) => {
    const el = event?.currentTarget;
    if (el) setBusy(el, true);
    try { await fn(); toast(done); await refresh(); } catch (e) { failed(e); if (el) setBusy(el, false); }
  };

  function denyDialog(r) {
    const note = h("textarea", { class: "textarea", rows: 3, maxlength: 300, "aria-label": "Reply to the owner" });
    const confirm = button("Deny", act(async () => { await api.post(`/api/admin/access-requests/${r.id}/deny`, { note: note.value.trim() }); dlg.close(); }, "Denied"), "btn-danger");
    const dlg = openDialog({ title: `Deny ${r.tenant}?`, subtitle: "The owner sees that the request was denied, with your reply if you write one.",
      body: field({ label: "Reply to the owner (optional)", control: note }), actions: [button("Cancel", () => dlg.close()), confirm] });
    note.focus();
  }

  function refresh() {
    return load(body, () => api.get("/api/admin/access-requests"), ({ pending, approved, decided }) => h("div", { class: "cx-body" },
      section("Waiting for a decision", table([{ label: "Customer", render: (r) => [r.tenant, h("small", { class: "sub" }, r.shop ?? "")] }, { label: "Owner", render: (r) => r.owner ?? "-" },
        { label: "Note", wrap: true, render: (r) => r.note ?? "" }, { label: "Asked", render: (r) => stamp(r.requested_at) },
        { label: "", render: (r) => (admin ? h("div", { class: "cx-row" }, button("Approve", act(() => api.post(`/api/admin/access-requests/${r.id}/approve`, {}), "Approved: the assistant is on"), "btn-primary btn-sm"), button("Deny", () => denyDialog(r)))
          : st("An admin decides", "warn")) }], pending, { empty: "No requests waiting." })),
      section("Approved", table([{ label: "Customer", key: "tenant" }, { label: "Owner", render: (r) => r.owner ?? "-" }, { label: "Approved", render: (r) => stamp(r.approved_at) },
        { label: "", render: (r) => (admin ? button("Revoke", async () => {
          if (await confirmDialog({ title: `Turn AI off for ${r.tenant}?`, message: "Their shop computers are refused at the AI service straight away. They can ask again later.", confirmLabel: "Revoke", danger: true })) {
            await act(() => api.post(`/api/admin/access/${r.tenant_id}/revoke`, {}), "AI access revoked")();
          }
        }, "btn-danger btn-sm") : "") }], approved, { empty: "No shop has AI access yet." })),
      section("Earlier decisions", table([{ label: "Customer", key: "tenant" }, { label: "Result", render: (r) => st(r.status === "approved" ? "Approved" : r.status === "denied" ? "Denied" : "Revoked", r.status === "approved" ? "ok" : "bad") },
        { label: "Decided", render: (r) => stamp(r.decided_at) }, { label: "Reply", wrap: true, render: (r) => r.decision_note ?? "" }], decided, { empty: "Nothing decided yet." }))));
  }
}
