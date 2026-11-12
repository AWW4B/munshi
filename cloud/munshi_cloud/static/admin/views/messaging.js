// Messaging: WhatsApp delivery, template approvals and failures. All preview until the gateway reports real numbers.
import { h, ago, fmtNumber, previewTag } from "/common/lib.js";
import { pageHead, loadInto, sectionHead, statusTag, meter } from "/app/desktop/ui.js";

export default async function messaging(page, route, ctx) {
  const body = h("div");
  page.replaceChildren(pageHead({ title: "Messaging", subtitle: "WhatsApp reminders and voice notes: are they arriving, and are the templates approved?" }), body);
  await loadInto(body, ctx, () => ctx.data.messaging(), ({ data: m, preview }) => {
    const pct = (v) => `${(v * 100).toFixed(1)}%`;
    return h("div", { class: "stack-lg" },
      preview && h("div", null, previewTag()),
      h("section", null, sectionHead("Delivery, last 30 days"),
        h("div", { class: "figure-row" }, [["Delivered", m.window.delivered, ""], ["Read", m.window.read, ""], ["Failed", m.window.failed, "owe"]].map(([l, v, tone]) => h("div", null, h("div", { class: "stat-label" }, l), h("div", { class: "stat-value" }, h("span", { class: "figure" }, pct(v))), meter(v, tone))))),
      h("section", null, sectionHead("Message templates"),
        h("div", { class: "table-wrap" }, h("table", { class: "table" },
          h("thead", null, h("tr", null, h("th", null, "Template"), h("th", null, "Language"), h("th", null, "WhatsApp approval"), h("th", { class: "num" }, "Sent"))),
          h("tbody", null, m.templates.map((t) => h("tr", null, h("td", { class: "cell-main" }, t.name), h("td", null, t.language), h("td", null, statusTag(t.status)), h("td", { class: "num" }, fmtNumber(t.sent))))))),
        h("p", { class: "hint" }, "Outside the 24-hour window WhatsApp only allows approved templates, so a pending template blocks reminders.")),
      h("section", null, sectionHead("Recent failures"),
        h("ul", { class: "list" }, m.failures.map((f) => h("li", null, h("span", { class: "grow" }, h("div", { class: "list-title" }, f.shop), h("div", { class: "list-sub" }, f.reason)), h("span", { class: "muted" }, ago(f.when)))))));
  });
}
