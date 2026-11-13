import { h, icon, head, section, load, table, ms, pct, num, stamp, shortId } from "../ui.js";
import { openDialog, setBusy, toast, go } from "/common/lib.js";

const parse = (text) => { try { return JSON.parse(text) ?? {}; } catch { return {}; } };

export default async function evals(page, route, ctx) {
  const body = h("div");
  const tools = h("div", { class: "dev-tools" });
  page.append(head({ title: "Evaluations", subtitle: "Repeatable checks of language handling, interpretation, memory and compaction. Offline runs need no model.", tools }), body);

  async function refresh() {
    await load(body, () => ctx.api.get("/api/dev/evals"), ({ items, running }) => {
      tools.replaceChildren();
      if (ctx.rank >= 2) {
        const start = (mode) => h("button", { class: `btn ${mode === "offline" ? "btn-primary" : "btn-secondary"} btn-sm`, type: "button", disabled: running, onclick: async (e) => {
          setBusy(e.currentTarget, true);
          try { await ctx.api.post("/api/dev/evals/run", { mode }); toast(`${mode === "live" ? "Live" : "Offline"} evaluation started.`); setTimeout(refresh, 2500); } catch (err) { toast(err.message, { tone: "error" }); } finally { setBusy(e.currentTarget, false); }
        } }, icon("refresh", 16), mode === "offline" ? "Run offline" : "Run live (uses the API)");
        tools.append(start("offline"), start("live"));
      }
      return h("div", null, running ? h("p", { class: "dev-note" }, "An evaluation is running. This page refreshes in a moment.") : null, table([
        { label: "Started", render: (r) => stamp(r.created_at, false) }, { label: "Run", mono: true, render: (r) => shortId(r.id) }, { label: "Mode", key: "mode" }, { label: "Model", mono: true, key: "model" },
        { label: "Cases", num: true, render: (r) => num(r.cases) }, { label: "Passed", num: true, render: (r) => num(r.passed) },
        { label: "Pass rate", num: true, render: (r) => (r.cases ? pct(r.passed / r.cases) : "-") }, { label: "Status", render: (r) => (r.finished_at ? "finished" : "running") }],
      items, { onRow: (r) => go(`evals/${r.id}`), empty: "No evaluations recorded yet. An admin can run one from here." }));
    });
  }
  await refresh();
  if (route.segments[1]) openRun(route.segments[1], ctx);
}

function openRun(id, ctx) {
  const body = h("div");
  openDialog({ title: `Evaluation ${shortId(id)}`, body, wide: true, onClose: () => go("evals", { replace: true }) });
  load(body, () => ctx.api.get(`/api/dev/evals/${encodeURIComponent(id)}`), (run) => {
    const summary = parse(run.summary), failed = run.results.filter((r) => !r.passed);
    return h("div", { class: "stack" },
      h("p", { class: "muted" }, `${run.passed}/${run.cases} passed · ${run.mode} mode · ${run.model ?? "no model"}`),
      table([{ label: "Category", key: "category" }, { label: "Cases", num: true, key: "cases" }, { label: "Passed", num: true, key: "passed" }, { label: "Rate", num: true, render: (r) => pct(r.cases ? r.passed / r.cases : null) }],
        Object.entries(summary.by_category ?? {}).map(([category, v]) => ({ category, ...v }))),
      failed.length ? h("div", null, h("h4", null, `Failed (${failed.length})`), table([{ label: "Case", mono: true, key: "case_id" }, { label: "Category", key: "category" }, { label: "Detail", wrap: true, render: (r) => r.detail || "-" }], failed)) : h("p", { class: "dev-note" }, "Every case passed."),
      summary.skipped ? h("p", { class: "faint" }, `${summary.skipped} case(s) skipped (they need a live model).`) : null);
  });
}
