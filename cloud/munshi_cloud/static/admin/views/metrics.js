// AI metrics: how the assistant is doing day by day over the last 30 days, and what each shop used this month.
// "Accuracy" is the share of requests the owner did NOT correct ("no, I meant...").
import { h, head, section, kpis, load, table, ms, pct, usd, num } from "/admin/console.js";
import { lineChart, compact } from "/admin/charts.js";

const line = (name, days, pick, tone) => ({ name, tone, points: days.map((d) => ({ x: d.at, y: pick(d) })) });
const card = (title, chart, legend) => h("div", { class: "chart-card" }, h("h3", null, title), chart, legend && h("p", { class: "cx-hint" }, legend));

export default async function metrics(page, route, ctx) {
  const body = h("div", { class: "cx-body" });
  page.append(head("AI metrics", "Last 30 days, per day. Times are measured on the shop computer from the question to the last word."), body);
  await load(body, () => ctx.api.get("/api/admin/ai/metrics"), ({ days, month, total }) => {
    const nonZero = (value) => value ?? null;
    return h("div", { class: "cx-body" },
      kpis([{ label: "Questions this month", value: num(total.questions) }, { label: "Failures this month", value: num(total.failures), bad: total.failures > 0 },
        { label: "Accuracy (not corrected)", value: total.accuracy == null ? "-" : pct(total.accuracy) }, { label: "Total time, p95", value: ms(total.p95_ms) }]),
      h("div", { class: "cx-grid" },
        card("Questions and failures per day", lineChart({ label: "Questions and failures per day", format: compact, series: [line("Questions", days, (d) => d.questions, "s0"), line("Failures", days, (d) => d.failures, "s4")] }), "Blue: questions. Red: failed or offline."),
        card("Total time per day", lineChart({ label: "Total time per day", format: ms, series: [line("p50", days, (d) => nonZero(d.p50_ms), "s0"), line("p95", days, (d) => nonZero(d.p95_ms), "s1")] }), "Blue: median (p50). Amber: slowest 5% (p95)."),
        card("Time to first token per day", lineChart({ label: "Time to first token per day", format: ms, series: [line("p50", days, (d) => nonZero(d.ttft_p50_ms), "s0"), line("p95", days, (d) => nonZero(d.ttft_p95_ms), "s1")] }), "Blue: median (p50). Amber: slowest 5% (p95)."),
        card("Accuracy (not corrected) per day", lineChart({ label: "Accuracy per day", format: (v) => pct(v, 0), series: [line("Accuracy", days, (d) => d.accuracy, "s2")] }), "Share of requests the owner did not correct. Days with no questions are left out."),
        card("Confirmations asked per day", lineChart({ label: "Confirmations asked per day", format: compact, series: [line("Confirmations", days, (d) => d.confirmations, "s3")] })),
        card("Tokens per day", lineChart({ label: "Tokens per day", format: compact, series: [line("Input", days, (d) => d.input_tokens, "s0"), line("Output", days, (d) => d.output_tokens, "s1")] }), "Blue: input. Amber: output."),
        card("Cost per day", lineChart({ label: "Cost per day", format: usd, series: [line("Cost", days, (d) => d.cost_usd, "s5")] }), "Estimated from the tokens the shop computers reported.")),
      section("Per shop, this month", table([{ label: "Shop", render: (m) => [m.shop, h("small", { class: "sub" }, m.tenant)] }, { label: "Questions", num: true, render: (m) => num(m.questions) },
        { label: "Failures", num: true, render: (m) => num(m.failures) }, { label: "Total, p95", num: true, render: (m) => ms(m.p95_ms) }, { label: "Accuracy", num: true, render: (m) => (m.accuracy == null ? "-" : pct(m.accuracy)) },
        { label: "Confirmations", num: true, render: (m) => num(m.confirmations) }, { label: "Tokens in", num: true, render: (m) => num(m.input_tokens) }, { label: "Tokens out", num: true, render: (m) => num(m.output_tokens) },
        { label: "Cost", num: true, render: (m) => usd(m.cost_usd) }], month, { empty: "No reported requests this month yet." })),
      section("Day by day", table([{ label: "Day", key: "date" }, { label: "Questions", num: true, render: (d) => num(d.questions) }, { label: "Failures", num: true, render: (d) => num(d.failures) },
        { label: "Total p50", num: true, render: (d) => ms(d.p50_ms) }, { label: "Total p95", num: true, render: (d) => ms(d.p95_ms) }, { label: "TTFT p50", num: true, render: (d) => ms(d.ttft_p50_ms) },
        { label: "TTFT p95", num: true, render: (d) => ms(d.ttft_p95_ms) }, { label: "Accuracy", num: true, render: (d) => (d.accuracy == null ? "-" : pct(d.accuracy)) }, { label: "Confirmations", num: true, render: (d) => num(d.confirmations) },
        { label: "Tokens in", num: true, render: (d) => num(d.input_tokens) }, { label: "Tokens out", num: true, render: (d) => num(d.output_tokens) }, { label: "Cost", num: true, render: (d) => usd(d.cost_usd) }],
      [...days].reverse(), { empty: "Nothing yet." })));
  });
}
