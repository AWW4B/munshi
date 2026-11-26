// Support: messages from the website's contact form, and whether WhatsApp reminders are being delivered. Contact details are personal data: staff only, every change audited.
import { h, head, section, load, table, st, pct, stamp } from "/admin/console.js";
import { seg, toast } from "/common/lib.js";

const TOPICS = { question: "Question", problem: "Problem", billing: "Billing", other: "Other" };
const STATUS = { open: "Open", in_progress: "In progress", closed: "Closed" };

export default async function support(page, route, ctx) {
  const body = h("div", { class: "cx-body" });
  const inbox = h("div"), messaging = h("div");
  page.append(head("Support", "Messages from the website and the state of customer reminders."), body);
  body.append(section("Messages", inbox), section("WhatsApp reminders", messaging, "Last 7 days"));
  let filter = "open";

  const paint = () => load(inbox, () => ctx.api.get(`/api/admin/support?status=${filter}`), ({ items, counts }) => {
    const tabs = seg(Object.entries(STATUS).map(([id, label]) => ({ id, label: `${label} (${counts[id] ?? 0})` })), filter, (id) => { filter = id; paint(); }).el;
    const cards = items.map((r) => {
      const status = h("select", { class: "select", "aria-label": "Status" }, Object.entries(STATUS).map(([v, l]) => h("option", { value: v, selected: v === r.status }, l)));
      const note = h("textarea", { class: "textarea", rows: 2, maxlength: 1000, placeholder: "Internal note, not shown to the sender", "aria-label": "Internal note" }, r.note ?? "");
      const save = h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: async () => {
        try { await ctx.api.post(`/api/admin/support/${r.id}`, { status: status.value, note: note.value }); toast("Saved"); paint(); } catch (e) { toast(e.message, { tone: "error" }); }
      } }, "Save");
      return h("article", { class: "cx-stack" }, h("div", { class: "cx-row" }, h("b", null, r.name), h("span", { class: "cx-hint" }, `${TOPICS[r.topic] ?? r.topic}, ${stamp(r.created_at)}`)),
        h("p", null, "Reach them on ", h("span", { class: "mono" }, r.contact)), h("div", { class: "block" }, r.message), h("div", { class: "cx-row" }, status, save), note, r.handled_by && h("p", { class: "cx-hint" }, `Last handled by ${r.handled_by}`));
    });
    return h("div", { class: "cx-stack" }, tabs, items.length ? cards : h("p", { class: "tbl-empty" }, "Nothing here. New messages from the website appear as soon as they are sent."));
  });

  paint();
  load(messaging, () => ctx.api.get("/api/admin/messaging"), (m) => h("div", { class: "cx-stack" },
    h("p", { class: m.configured ? "cx-note" : "cx-note warn" }, m.configured ? `Provider: ${m.provider}.` : "No messaging provider is configured, so no reminders are sent."),
    table([{ label: "Delivered", render: () => pct(m.window.delivered) }, { label: "Read", render: () => pct(m.window.read) }, { label: "Failed", render: () => pct(m.window.failed) }], [{}]),
    m.templates.length ? table([{ label: "Template", key: "name" }, { label: "Language", key: "language" }, { label: "Status", render: (t) => st(t.status, t.status === "APPROVED" ? "ok" : "warn") }, { label: "Sent this month", num: true, key: "sent" }], m.templates) : null,
    m.failures.length ? table([{ label: "When", render: (f) => stamp(f.when) }, { label: "Shop", key: "shop" }, { label: "Reason", wrap: true, key: "reason" }], m.failures) : null));
}
