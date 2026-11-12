// AI quality: which versions are live and how they score against the targets in the requirements.
import { h, icon, toast, previewTag, confirmDialog } from "/common/lib.js";
import { pageHead, loadInto, sectionHead } from "/app/desktop/ui.js";

export default async function quality(page, route, ctx) {
  const body = h("div");
  page.replaceChildren(pageHead({ title: "AI quality", subtitle: "Is Munshi understanding people, and is every number still coming from their records?" }), body);
  await loadInto(body, ctx, () => ctx.data.quality(), ({ data: q, preview }) => h("div", { class: "stack-lg" },
    preview && h("div", null, previewTag()),
    h("section", null, sectionHead("Live versions", { action: h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: async () => { if (await confirmDialog({ title: "Roll back to the previous versions?", message: "All customers move to the previous model, prompt and query catalogue in one deploy.", confirmLabel: "Roll back", danger: true })) toast("Preview only: nothing was rolled back."); } }, icon("undo", 16), "Roll back") }),
      h("div", { class: "version-grid" }, Object.entries(q.versions).map(([k, v]) => h("div", null, h("div", { class: "stat-label" }, { planner: "Planner model", catalogue: "Query catalogue", prompt: "Prompt", asr: "Speech recognition" }[k] ?? k), h("code", null, v))))),
    h("section", null, sectionHead("Against the targets"),
      h("div", null, q.metrics.map((m) => h("div", { class: "metric-row" }, h("div", null, h("div", { class: "list-title" }, m.label), h("div", { class: "list-sub" }, `Target: ${m.target}`)), h("div", { class: "row" }, h("span", { class: "metric-value" }, m.value), h("span", { class: `tag ${m.ok ? "tag-ok" : "tag-warn"}` }, m.ok ? "On target" : "Below target")))))),
    h("p", { class: "hint" }, "Figures come from the evaluation set and from audit sampling of real questions.")));
}
