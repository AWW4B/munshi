import { h, head, section, card, load, table, rangeControl, ms, num } from "../ui.js";
import { barChart } from "../chart.js";

const NAMES = { ttft: "Time to first token", total: "Total request time", stt: "Speech to text", tts: "Text to speech", memory: "Memory retrieval", compaction: "Compaction" };

export default async function performance(page, route, ctx) {
  const body = h("div");
  page.append(head({ title: "Performance", subtitle: "Percentiles over the requests in range. Each stage is measured separately.", tools: rangeControl(ctx, route) }), body);
  await load(body, () => ctx.get("/api/dev/performance"), (p) => h("div", null,
    section("Latency by stage", table([
      { label: "Stage", render: (r) => NAMES[r.name] }, { label: "Samples", num: true, render: (r) => num(r.count) }, { label: "p50", num: true, render: (r) => ms(r.p50) },
      { label: "p95", num: true, render: (r) => ms(r.p95) }, { label: "p99", num: true, render: (r) => ms(r.p99) }, { label: "Max", num: true, render: (r) => ms(r.max) }],
    Object.entries(p.metrics).map(([name, s]) => ({ name, ...s })))),
    h("div", { class: "dev-section dev-grid" },
      card("Provider latency by component", table([
        { label: "Component", key: "name" }, { label: "Calls", num: true, render: (r) => num(r.calls) }, { label: "p50", num: true, render: (r) => ms(r.p50) }, { label: "p95", num: true, render: (r) => ms(r.p95) }, { label: "Failed", num: true, render: (r) => num(r.failed) }],
      Object.entries(p.api_latency_by_component).map(([name, s]) => ({ name, ...s })), { empty: "No model calls in this range." })),
      card("Requests by retries", barChart({ bars: p.retry_histogram.map((r) => ({ label: `${r.retries}`, value: r.requests })), label: "Requests by number of retries" }), `${num(p.failed_requests)} failed`))));
}
