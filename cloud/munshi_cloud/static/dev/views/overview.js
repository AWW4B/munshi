import { h, head, section, card, kpis, load, table, statusTag, rangeControl, ms, pct, usd, num, stamp, shortId } from "../ui.js";
import { lineChart, shareBar, compact } from "../chart.js";
import { go } from "/common/lib.js";

const points = (data) => data.points.map((p) => ({ x: p.t, y: p.value }));
const xFormat = (days) => (x) => new Date(x * 1000).toLocaleString(undefined, days <= 2 ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short" });

export default async function overview(page, route, ctx) {
  const body = h("div");
  page.append(head({ title: "Overview", subtitle: `Last ${ctx.days === 1 ? "24 hours" : `${ctx.days} days`}`, tools: rangeControl(ctx, route) }), body);

  await load(body, async () => {
    const [summary, requests, errors, latency, ttft, tokens, components] = await Promise.all([
      ctx.get("/api/dev/summary"), ctx.get("/api/dev/timeseries", { metric: "requests" }), ctx.get("/api/dev/timeseries", { metric: "errors" }),
      ctx.get("/api/dev/timeseries", { metric: "latency_p95" }), ctx.get("/api/dev/timeseries", { metric: "ttft_p95" }), ctx.get("/api/dev/timeseries", { metric: "tokens" }),
      ctx.get("/api/dev/usage/components")]);
    return { summary, requests, errors, latency, ttft, tokens, components };
  }, ({ summary: s, requests, errors, latency, ttft, tokens, components }) => {
    const fx = xFormat(ctx.days);
    const tokenParts = components.items.map((c) => ({ label: c.component, value: (c.input_tokens ?? 0) + (c.output_tokens ?? 0) })).filter((p) => p.value > 0);
    return h("div", null,
      s.truncated && h("p", { class: "dev-note" }, "This range has more requests than the portal reads at once. Figures cover the most recent part of it."),
      kpis([
        { label: "Requests", value: num(s.requests) },
        { label: "Error rate", value: pct(s.error_rate), sub: `${num(s.errors)} failed`, tone: s.error_rate > 0.05 ? "bad" : null },
        { label: "Latency p95", value: ms(s.latency_ms.p95), sub: `p50 ${ms(s.latency_ms.p50)}` },
        { label: "First token p95", value: ms(s.ttft_ms.p95), sub: `p50 ${ms(s.ttft_ms.p50)}` },
        { label: "Tokens", value: compact(s.input_tokens + s.output_tokens), sub: `${compact(s.input_tokens)} in · ${compact(s.output_tokens)} out` },
        { label: "Estimated cost", value: usd(s.cost_usd) },
        { label: "Asked to confirm", value: pct(s.confirmation_rate), sub: `corrected ${pct(s.correction_rate)}` },
        { label: "Compactions", value: num(s.compaction_runs), sub: s.compaction_failures ? `${s.compaction_failures} failed` : "none failed", tone: s.compaction_failures ? "bad" : null },
      ]),
      h("div", { class: "dev-section dev-grid" },
        card("Requests", lineChart({ series: [{ name: "Requests", points: points(requests) }, { name: "Errors", points: points(errors), tone: "s3" }], label: "Requests and errors over time", xFormat: fx })),
        card("Latency p95", lineChart({ series: [{ name: "Total", points: points(latency) }, { name: "First token", points: points(ttft), tone: "s2" }], label: "p95 latency and first-token time", format: ms, xFormat: fx })),
        card("Tokens", lineChart({ series: [{ name: "Tokens", points: points(tokens) }], label: "Tokens over time", xFormat: fx })),
        card("Tokens by component", tokenParts.length ? shareBar(tokenParts) : h("p", { class: "dev-note" }, "No model calls in this range."))),
      section("Live", live(ctx)));
  });
  return () => { stopLive?.(); stopLive = null; };
}

/** Near-real-time feed: Server-Sent Events read with fetch (EventSource cannot send the bearer token). */
function live(ctx) {
  const dot = h("i", { class: "live-dot" });
  const status = h("span", { class: "hint" }, "Connecting");
  const list = h("div");
  const box = card(h("span", null, dot, "Newest requests"), list, status);
  const seen = [];
  const controller = new AbortController();
  const render = () => list.replaceChildren(table([
    { label: "When", render: (r) => stamp(r.created_at) }, { label: "Request", mono: true, render: (r) => shortId(r.id) }, { label: "Channel", key: "channel" }, { label: "Language", key: "language" },
    { label: "Status", render: (r) => statusTag(r.status) }, { label: "Total", num: true, render: (r) => ms(r.total_ms) }, { label: "First token", num: true, render: (r) => ms(r.ttft_ms) },
    { label: "Tokens", num: true, render: (r) => num((r.input_tokens ?? 0) + (r.output_tokens ?? 0)) }],
  seen, { onRow: ctx.rank >= 1 ? (r) => go(`requests/${r.id}`) : undefined, empty: "Waiting for requests." }));
  render();
  (async () => {
    try {
      const res = await fetch("/api/dev/stream?interval=3", { headers: { Authorization: `Bearer ${ctx.api.token.get()}`, Accept: "text/event-stream" }, signal: controller.signal });
      if (!res.ok || !res.body) throw new Error(`stream ${res.status}`);
      dot.classList.add("on");
      status.textContent = "Live";
      const reader = res.body.getReader(), decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let end;
        while ((end = buffer.indexOf("\n\n")) >= 0) {
          const chunk = buffer.slice(0, end);
          buffer = buffer.slice(end + 2);
          if (!chunk.startsWith("data: ")) continue;
          const { items } = JSON.parse(chunk.slice(6));
          if (items.length) { seen.unshift(...items.reverse()); seen.length = Math.min(seen.length, 12); render(); }
        }
      }
    } catch (error) {
      if (error.name === "AbortError") return;
      dot.classList.remove("on");
      status.textContent = "Disconnected";
    }
  })();
  stopLive = () => controller.abort();
  return box;
}
let stopLive = null;
