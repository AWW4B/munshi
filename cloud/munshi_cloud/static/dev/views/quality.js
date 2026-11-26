// Quality: how well questions were understood, evaluation runs (list, detail, start one) and memory compaction history.
import { h, head, section, load, table, kv, kpis, st, ms, pct, num, stamp } from "/admin/console.js";
import { barChart, shareBar } from "/admin/charts.js";
import { openDialog, toast, setBusy } from "/common/lib.js";
import { range, rangeLabel } from "../lib.js";

export default async function quality(page, route, ctx) {
  const body = h("div", { class: "cx-body" });
  const evalHost = h("div");
  page.append(head("Quality", rangeLabel(ctx), range(ctx, route)), body);
  let timer = null;

  await load(body, async () => { const [q, c] = await Promise.all([ctx.get("/api/dev/quality"), ctx.api.get("/api/dev/memory/compactions")]); return { q, c }; }, ({ q, c }) => {
    const hl = q.human_in_the_loop, m = q.memory, k = q.compaction;
    const conf = (name, d) => h("div", { class: "chart-card" }, h("h3", null, `${name}${d.mean != null ? `, mean ${d.mean}` : ""}`), barChart({ label: `${name} confidence`, height: 140, bars: d.buckets.map((b) => ({ label: b.label, value: b.count })) }));
    paintEvals();
    return h("div", { class: "cx-body" },
      kpis([{ label: "Asked to confirm", value: pct(hl.confirmation_rate), sub: `${num(hl.confirmations)} of ${num(q.requests)}` }, { label: "Corrected by the owner", value: num(hl.corrections) },
        { label: "Thumbs up / down", value: `${num(hl.thumbs_up)} / ${num(hl.thumbs_down)}` }, { label: "Memory rated helpful", value: pct(m.effectiveness, 0), sub: `${num(m.active_items)} active items` }]),
      section("Confidence", h("div", { class: "cx-grid" }, conf("Speech to text", q.confidence.stt), conf("Language", q.confidence.language), conf("Interpretation", q.confidence.interpretation), conf("Translation", q.confidence.translation)), q.language_identification_eval.note),
      Object.keys(q.languages).length > 1 || q.requests ? section("Languages", shareBar(Object.entries(q.languages).map(([label, value]) => ({ label, value })))) : null,
      section("Evaluations", evalHost, "Offline runs use recorded model answers; live runs call the primary model."),
      section("Memory compaction", h("div", { class: "cx-body" }, kv([["Runs in range", num(k.runs)], ["Failed", num(k.failed)], ["Used fallback", num(k.fallback)], ["Mean coverage", pct(k.mean_coverage)], ["Mean reduction", pct(k.mean_reduction)], ["Items restored by the guard", num(k.items_restored_by_guard)]]),
        table([{ label: "Started", render: (r) => stamp(r.started_at) }, { label: "Status", render: (r) => st(r.status, r.status === "failed" ? "bad" : r.status === "fallback" ? "warn" : "ok") }, { label: "Messages", num: true, render: (r) => num(r.messages_compacted) },
          { label: "Tokens before", num: true, render: (r) => num(r.tokens_before) }, { label: "After", num: true, render: (r) => num(r.tokens_after) }, { label: "Took", num: true, render: (r) => ms(r.duration_ms) }, { label: "Error", wrap: true, key: "error" }], c.items, { empty: "No compactions yet." }))));
  });

  async function paintEvals() {
    const data = await ctx.api.get("/api/dev/evals").catch((e) => ({ error: e.message, items: [] }));
    if (data.error) return evalHost.replaceChildren(h("p", { class: "tbl-empty" }, data.error));
    const mode = h("select", { class: "select", "aria-label": "Evaluation mode" }, h("option", { value: "offline" }, "Offline"), h("option", { value: "live" }, "Live"));
    const run = h("button", { class: "btn btn-primary btn-sm", type: "button", disabled: data.running || ctx.rank < 2, title: ctx.rank < 2 ? "Admins only" : null, onclick: async () => {
      setBusy(run, true);
      try { await ctx.api.post("/api/dev/evals/run", { mode: mode.value }); toast("Evaluation started"); paintEvals(); } catch (e) { toast(e.message, { tone: "error" }); } finally { setBusy(run, false); }
    } }, data.running ? "Running..." : "Run evaluation");
    evalHost.replaceChildren(h("div", { class: "cx-stack" }, h("div", { class: "cx-row" }, mode, run),
      table([{ label: "Started", render: (r) => stamp(r.created_at) }, { label: "Mode", key: "mode" }, { label: "Model", render: (r) => r.model ?? "-" }, { label: "Passed", num: true, render: (r) => (r.finished_at ? `${r.passed} of ${r.cases}` : "running") },
        { label: "Rate", num: true, render: (r) => (r.cases ? pct(r.passed / r.cases) : "-") }], data.items, { onRow: (r) => openRun(r.id), empty: "No evaluation runs yet." })));
    clearTimeout(timer);
    if (data.running) timer = setTimeout(() => { if (evalHost.isConnected) paintEvals(); }, 3000);
  }

  function openRun(id) {
    const host = h("div", { class: "cx-detail" });
    openDialog({ variant: "drawer", wide: true, title: "Evaluation run", subtitle: id, body: host });
    load(host, () => ctx.api.get(`/api/dev/evals/${encodeURIComponent(id)}`), (r) => h("div", null,
      kv([["Mode", r.mode], ["Model", r.model], ["Passed", r.cases ? `${r.passed} of ${r.cases}` : null], ["Started", stamp(r.created_at)]]),
      h("h3", null, "Cases"), table([{ label: "Case", key: "case_id" }, { label: "Category", key: "category" }, { label: "Result", render: (x) => st(x.passed ? "Pass" : "Fail", x.passed ? "ok" : "bad") }, { label: "Time", num: true, render: (x) => ms(x.latency_ms) },
        { label: "Detail", wrap: true, render: (x) => x.detail ?? "" }], r.results, { empty: "No results stored." })));
  }
  return () => clearTimeout(timer);
}
