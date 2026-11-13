import { h, head, section, load, table, statusTag, ms, pct, num, stamp, shortId } from "../ui.js";

const parse = (text) => { try { return JSON.parse(text) ?? {}; } catch { return {}; } };

export default async function memory(page, route, ctx) {
  const body = h("div");
  page.append(head({ title: "Memory and compaction", subtitle: "When the conversation context was compacted, what it cost, and whether anything important was lost." }), body);
  await load(body, () => ctx.api.get("/api/dev/memory/compactions"), ({ items }) => h("div", null,
    h("p", { class: "dev-note" }, "A run starts when a thread passes its trigger (60% of the model's context window, capped). The guard restores any protected fact (amounts, names, dates, promises) the summary dropped."),
    table([
      { label: "Started", render: (r) => stamp(r.started_at, false) }, { label: "Thread", mono: true, render: (r) => shortId(r.thread_id) }, { label: "Status", render: (r) => statusTag(r.status === "ok" ? "ok" : r.status === "failed" ? "error" : r.status) },
      { label: "Trigger", num: true, render: (r) => `${num(r.trigger_tokens)} / ${num(r.threshold_tokens)}` }, { label: "Before", num: true, render: (r) => num(r.tokens_before) }, { label: "After", num: true, render: (r) => num(r.tokens_after) },
      { label: "Reduced", num: true, render: (r) => (r.tokens_before ? pct(1 - (r.tokens_after ?? 0) / r.tokens_before, 0) : "-") }, { label: "Messages", num: true, render: (r) => num(r.messages_compacted) },
      { label: "Coverage", num: true, render: (r) => { const q = parse(r.quality_json); return q.coverage == null ? "-" : pct(q.coverage, 0); } },
      { label: "Restored", num: true, render: (r) => { const q = parse(r.quality_json); return q.restored_items ?? "-"; } },
      { label: "Model tokens", num: true, render: (r) => num((r.input_tokens ?? 0) + (r.output_tokens ?? 0)) }, { label: "Time", num: true, render: (r) => ms(r.duration_ms) },
      { label: "Error", wrap: true, render: (r) => r.error || "" }], items, { empty: "No compaction has run yet. It starts only when a conversation grows past its trigger." })));
}
