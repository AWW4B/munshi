import { h, head, section, card, kpis, load, table, rangeControl, pct, num } from "../ui.js";
import { barChart, shareBar } from "../chart.js";

export default async function quality(page, route, ctx) {
  const body = h("div");
  page.append(head({ title: "Quality", subtitle: "Confidence, human confirmation, corrections and memory effectiveness. Accuracy itself comes from evaluations, not from production traffic.", tools: rangeControl(ctx, route) }), body);
  await load(body, () => ctx.get("/api/dev/quality"), (q) => {
    const hl = q.human_in_the_loop, m = q.memory, c = q.compaction, e = q.language_identification_eval;
    const conf = (key, title) => card(title, barChart({ bars: q.confidence[key].buckets.map((b) => ({ label: b.label, value: b.count })), label: `${title} confidence distribution`, height: 150 }), q.confidence[key].mean == null ? "no data" : `mean ${q.confidence[key].mean}`);
    const languages = Object.entries(q.languages).map(([label, value]) => ({ label, value }));
    return h("div", null,
      kpis([
        { label: "Requests", value: num(q.requests) }, { label: "Asked to confirm", value: pct(hl.confirmation_rate), sub: `${num(hl.confirmations)} requests` },
        { label: "Corrected", value: num(hl.corrections) }, { label: "Thumbs up / down", value: `${num(hl.thumbs_up)} / ${num(hl.thumbs_down)}` },
        { label: "Memory effectiveness", value: m.effectiveness == null ? "-" : pct(m.effectiveness), sub: `${num(m.active_items)} items, used ${num(m.times_used)} times` }]),
      h("div", { class: "dev-section dev-grid" }, conf("stt", "Speech to text"), conf("language", "Language"), conf("interpretation", "Interpretation"), conf("translation", "Translation")),
      h("div", { class: "dev-section dev-grid" },
        card("Language mix", languages.length ? shareBar(languages) : h("p", { class: "dev-note" }, "No requests in this range.")),
        card("Why Munshi asked to confirm", table([{ label: "Reason", key: "reason" }, { label: "Requests", num: true, key: "n" }], Object.entries(hl.reasons).map(([reason, n]) => ({ reason, n })).sort((a, b) => b.n - a.n), { empty: "Nothing needed confirmation." }))),
      section("Compaction", kpis([
        { label: "Runs", value: num(c.runs), sub: `${c.failed} failed, ${c.fallback} fallback`, tone: c.failed ? "bad" : null },
        { label: "Mean context reduction", value: c.mean_reduction == null ? "-" : pct(c.mean_reduction) }, { label: "Mean coverage", value: c.mean_coverage == null ? "-" : pct(c.mean_coverage), sub: "of facts kept" },
        { label: "Restored by guard", value: num(c.items_restored_by_guard), sub: "facts the summary dropped" }])),
      h("p", { class: "dev-note" }, `Language identification accuracy (ground truth): ${e.cases ? `${e.passed}/${e.cases} on the latest evaluation. ` : "no evaluation recorded yet. "}${e.note}`));
  });
}
