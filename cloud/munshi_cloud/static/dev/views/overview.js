// Overview: the headline figures, two time series, performance percentiles and where the tokens and money go.
import { h, head, section, kpis, load, table, ms, pct, usd, num } from "/admin/console.js";
import { lineChart, shareBar } from "/admin/charts.js";
import { range, rangeLabel } from "../lib.js";

const points = (d) => d.points.map((p) => ({ x: p.t, y: p.value }));

export default async function overview(page, route, ctx) {
  const body = h("div", { class: "cx-body" });
  page.append(head("Overview", rangeLabel(ctx), range(ctx, route)), body);
  const fx = (x) => new Date(x * 1000).toLocaleString(undefined, ctx.days <= 2 ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short" });
  await load(body, async () => {
    const [s, reqs, errs, lat, perf, models, comps] = await Promise.all([ctx.get("/api/dev/summary"), ctx.get("/api/dev/timeseries", { metric: "requests" }), ctx.get("/api/dev/timeseries", { metric: "errors" }),
      ctx.get("/api/dev/timeseries", { metric: "latency_p95" }), ctx.get("/api/dev/performance"), ctx.get("/api/dev/usage/models"), ctx.get("/api/dev/usage/components")]);
    return { s, reqs, errs, lat, perf, models, comps };
  }, ({ s, reqs, errs, lat, perf, models, comps }) => {
    const split = comps.items.map((c) => ({ label: c.component, value: (c.input_tokens ?? 0) + (c.output_tokens ?? 0) })).filter((p) => p.value > 0);
    const stage = (name) => ({ stage: name, ...perf.metrics[name] });
    return h("div", { class: "cx-body" },
      s.truncated && h("p", { class: "cx-note warn" }, "This range has more requests than the portal reads at once. Figures cover the most recent part of it."),
      kpis([{ label: "Requests", value: num(s.requests) }, { label: "Error rate", value: pct(s.error_rate), sub: `${num(s.errors)} failed`, bad: s.error_rate > 0.05 },
        { label: "Reply time, p95", value: ms(s.latency_ms.p95), sub: `median ${ms(s.latency_ms.p50)}` }, { label: "AI cost", value: usd(s.cost_usd), sub: `${num(s.input_tokens + s.output_tokens)} tokens` }]),
      h("div", { class: "cx-grid" },
        h("div", { class: "chart-card" }, h("h3", null, "Requests and errors"), lineChart({ label: "Requests and errors over time", xFormat: fx, series: [{ name: "Requests", points: points(reqs), tone: "s0" }, { name: "Errors", points: points(errs), tone: "s4" }] })),
        h("div", { class: "chart-card" }, h("h3", null, "Reply time, p95"), lineChart({ label: "95th percentile reply time", xFormat: fx, format: ms, series: [{ name: "p95", points: points(lat), tone: "s1" }] }))),
      section("Performance", table([{ label: "Stage", key: "stage" }, { label: "Samples", num: true, render: (r) => num(r.count) }, { label: "p50", num: true, render: (r) => ms(r.p50) },
        { label: "p95", num: true, render: (r) => ms(r.p95) }, { label: "p99", num: true, render: (r) => ms(r.p99) }, { label: "Max", num: true, render: (r) => ms(r.max) }],
      ["total", "ttft", "stt", "tts", "memory", "compaction"].map(stage).filter((r) => r.count), { empty: "No timings in this range." }), "Total is the whole reply; first token is when the answer starts."),
      h("div", { class: "cx-grid" },
        section("Models", table([{ label: "Model", render: (r) => `${r.provider} / ${r.model}` }, { label: "Calls", num: true, render: (r) => num(r.calls) }, { label: "Tokens", num: true, render: (r) => num((r.input_tokens ?? 0) + (r.output_tokens ?? 0)) },
          { label: "Cost", num: true, render: (r) => usd(r.cost_usd) }, { label: "Avg", num: true, render: (r) => ms(r.avg_ms) }, { label: "Errors", num: true, render: (r) => num(r.errors) }], models.items, { empty: "No model calls." })),
        section("Tokens by component", split.length ? shareBar(split) : h("p", { class: "tbl-empty" }, "No token use in this range."))));
  });
}
