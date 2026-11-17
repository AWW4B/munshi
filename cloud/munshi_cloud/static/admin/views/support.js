// Support requests sent from the public website. Contact details are personal data: shown to staff only, and every change is audited.
import { h, ago, seg, toast, emptyState } from "/common/lib.js";
import { pageHead, loadInto } from "/app/desktop/ui.js";

const TOPICS = { question: "Question", problem: "Problem", billing: "Billing", other: "Other" };
const STATUS = { open: "Open", in_progress: "In progress", closed: "Closed" };

export default async function support(page, route, ctx) {
  const body = h("div");
  page.replaceChildren(pageHead({ title: "Support", subtitle: "Messages from the website's contact form." }), body);
  let filter = "open";
  const paint = () => loadInto(body, ctx, () => ctx.api.get(`/api/admin/support?status=${filter}`), ({ items, counts }) => {
    const tabs = seg(Object.entries(STATUS).map(([id, label]) => ({ id, label: `${label} (${counts[id] ?? 0})` })), filter, (id) => { filter = id; paint(); }).el;
    const cards = items.map((r) => {
      const status = h("select", { class: "select", "aria-label": "Status" }, Object.entries(STATUS).map(([v, l]) => h("option", { value: v, selected: v === r.status }, l)));
      const note = h("textarea", { class: "input", rows: 2, maxlength: 1000, placeholder: "Internal note (not shown to the sender)" }, r.note ?? "");
      const save = h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: async () => {
        try { await ctx.api.post(`/api/admin/support/${r.id}`, { status: status.value, note: note.value }); toast("Saved."); paint(); } catch (e) { toast(e.message, { tone: "error" }); }
      } }, "Save");
      return h("article", { class: "card" }, h("div", { class: "row" }, h("b", null, r.name), h("span", { class: "muted" }, ` · ${TOPICS[r.topic] ?? r.topic} · ${ago(r.created_at)} · ${r.id}`)),
        h("p", null, h("span", { class: "muted" }, "Reach them on: "), h("span", { class: "mono" }, r.contact), r.language === "ur" ? h("span", { class: "tag" }, " Urdu") : ""),
        h("p", { class: "textblock" }, r.message), h("div", { class: "row" }, status, save), note, r.handled_by ? h("p", { class: "muted" }, `Last handled by ${r.handled_by}`) : "");
    });
    return h("div", { class: "stack" }, tabs, items.length ? cards : emptyState({ icon: "inbox", title: "Nothing here", body: "New messages from the website appear as soon as they are sent." }));
  });
  await paint();
}
