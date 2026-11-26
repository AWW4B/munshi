// Requests: every AI request in the range, an errors-only filter, and one request in full. Text is redacted; an admin can reveal it with a recorded reason.
import { h, head, section, load, table, kv, st, ms, usd, num, stamp } from "/admin/console.js";
import { openDialog, field, setBusy, seg, icon } from "/common/lib.js";
import { range, rangeLabel, statusTag } from "../lib.js";

const SIZE = 25;
let only = "all";     // kept while the person moves between views
let pageNo = 0;

export default async function requests(page, route, ctx) {
  const body = h("div", { class: "cx-body" });
  const filter = seg([{ id: "all", label: "All requests" }, { id: "failed", label: "Errors only" }], only, (id) => { only = id; pageNo = 0; paint(); }).el;
  page.append(head("Requests", `${rangeLabel(ctx)}. Question and answer text is redacted.`, [filter, range(ctx, route)]), body);
  paint();

  function paint() {
    load(body, async () => {
      const params = { page: String(pageNo), page_size: String(SIZE), ...(only === "failed" ? { status: "failed" } : {}) };
      const [list, errors] = await Promise.all([ctx.get("/api/dev/requests", params), only === "failed" ? ctx.get("/api/dev/errors") : null]);
      return { list, errors };
    }, ({ list, errors }) => {
      const last = Math.max(0, Math.ceil(list.total / SIZE) - 1);
      const prev = h("button", { class: "btn btn-secondary btn-sm", type: "button", disabled: pageNo <= 0, onclick: () => { pageNo--; paint(); } }, "Previous");
      const next = h("button", { class: "btn btn-secondary btn-sm", type: "button", disabled: pageNo >= last, onclick: () => { pageNo++; paint(); } }, "Next");
      return h("div", { class: "cx-body" },
        errors && section("Common errors", table([{ label: "Where", render: (e) => e.component ?? "request" }, { label: "Message", wrap: true, render: (e) => e.message ?? e.error ?? e.status },
          { label: "Count", num: true, render: (e) => num(e.count ?? e.n) }, { label: "Last seen", render: (e) => stamp(e.last_seen) }],
        [...errors.call_errors, ...errors.request_failures], { empty: "No errors in this range." })),
        section(only === "failed" ? "Failed requests" : "All requests", h("div", null, table([
          { label: "When", render: (r) => stamp(r.created_at, true) }, { label: "Status", render: (r) => statusTag(r.status) }, { label: "Language", key: "language" }, { label: "Model", key: "model" },
          { label: "Reply", num: true, render: (r) => ms(r.total_ms) }, { label: "Tokens", num: true, render: (r) => num((r.input_tokens ?? 0) + (r.output_tokens ?? 0)) },
          { label: "Question", wrap: true, render: (r) => r.error || r.query || "" }], list.items, { onRow: (r) => openRequest(r.id, ctx), empty: "No requests match." }),
        h("div", { class: "cx-pager" }, h("span", null, `${num(list.total)} requests, page ${pageNo + 1} of ${last + 1}`), h("span", { class: "cx-row" }, prev, next)))));
    });
  }
}

function openRequest(id, ctx) {
  const host = h("div", { class: "cx-detail" });
  openDialog({ variant: "drawer", wide: true, title: "Request", subtitle: id, body: host });
  const build = (r) => {
    const tokens = (r.input_tokens ?? 0) + (r.output_tokens ?? 0);
    const conf = (v) => (v == null ? null : v.toFixed(2));
    const block = (title, value) => value ? [h("h3", null, title), h("div", { class: "block" }, value)] : null;
    return h("div", null,
      h("p", { class: "cx-note" }, r.revealed ? "Raw content is shown. This view is recorded in the audit log." : `Text is redacted: phones, ID numbers, emails, card numbers, secrets. Stored content mode: ${r.content_mode}.`),
      h("h3", null, "Summary"),
      kv([["Status", statusTag(r.status)], ["When", stamp(r.created_at, true)], ["Shop", r.tenant_id], ["Channel", r.channel], ["Language", r.language], ["Model", `${r.provider ?? "-"} / ${r.model ?? "-"}`],
        ["Prompt version", r.config.prompt_version], ["Reply time", ms(r.total_ms)], ["First token", ms(r.ttft_ms)], ["Tokens", `${num(r.input_tokens)} in, ${num(r.output_tokens)} out (${num(tokens)})`], ["Cost", usd(r.cost_usd)], ["Retries", r.retries]]),
      h("h3", null, "Confidence"),
      kv([["Speech to text", conf(r.stt_confidence)], ["Language", conf(r.language_confidence)], ["Interpretation", conf(r.interpretation_confidence)], ["Translation", conf(r.translation_confidence)],
        ["Asked to confirm", r.needed_confirmation ? `Yes: ${r.confirmation_reason ?? ""}` : "No"], ["Corrected by user", r.user_corrected ? "Yes" : "No"], ["Feedback", r.feedback]]),
      h("h3", null, "Model calls"),
      r.calls.length ? table([{ label: "Component", key: "component" }, { label: "Model", render: (c) => `${c.provider}/${c.model}` }, { label: "Status", render: (c) => st(c.status, c.status === "error" ? "bad" : "ok") },
        { label: "In", num: true, render: (c) => num(c.input_tokens) }, { label: "Out", num: true, render: (c) => num(c.output_tokens) }, { label: "Time", num: true, render: (c) => ms(c.total_ms) }], r.calls) : h("p", { class: "cx-hint" }, "No model call: answered without one."),
      trace(r.trace),
      block("Transcript", r.transcript), block("Question", r.query), block("Interpretation", r.interpretation), block("Answer", r.output), block("Error", r.error),
      r.revealed && r.memory_items?.length ? [h("h3", null, "Memory used"), h("ul", null, r.memory_items.map((m) => h("li", null, `${m.layer}: ${m.content}`)))] : null,
      ctx.rank >= 2 && !r.revealed ? h("p", null, h("button", { class: "btn btn-secondary", type: "button", onclick: () => askReason(r.id, ctx, (full) => host.replaceChildren(build(full))) }, icon("eye", 16), "Show raw content")) : null);
  };
  load(host, () => ctx.api.get(`/api/dev/requests/${encodeURIComponent(id)}`), build);
}

/** What the model was given and what changed, as stored (redacted unless revealed). */
function trace(t) {
  if (!t) return null;
  const parts = [];
  const pre = (text) => h("div", { class: "block" }, text ?? "(not stored in this privacy mode)");
  if (t.context) {
    const layers = Object.entries(t.context.by_layer);
    parts.push(h("h3", null, `Memory given to the model (${num(t.context.used_tokens)} of ${num(t.context.budget_tokens)} tokens)`),
      layers.length ? layers.map(([layer, lines]) => h("details", null, h("summary", null, `${layer} (${lines.length})`), h("ul", null, lines.map((l) => h("li", null, l.text ?? "(not stored)"))))) : h("p", { class: "cx-hint" }, "No memory was attached."));
  }
  if (t.prompts?.length) parts.push(h("h3", null, "Prompts sent"), t.prompts.map((p) => h("details", null, h("summary", null, `${p.component}, ${p.model}`), pre(typeof p.messages === "string" ? p.messages : null), pre(p.response))));
  if (t.tool_calls?.length) parts.push(h("h3", null, "Questions to the shop computer"), h("ul", null, t.tool_calls.map((c) => h("li", null, `${c.dataset ?? c.kind}: ${c.status}${c.row_count != null ? `, ${c.row_count} rows` : ""}${c.elapsed_ms != null ? `, ${ms(c.elapsed_ms)}` : ""}`))));
  if (t.timings?.length) parts.push(h("h3", null, "Stage timings"), h("p", null, t.timings.map((x) => `${x.stage.replace("_ms", "")} ${ms(x.duration_ms)}`).join(", ")));
  return parts.length ? parts : null;
}

function askReason(id, ctx, done) {
  const input = h("input", { class: "input", maxlength: 200, placeholder: "For example: checking a wrong-amount report" });
  const error = h("p", { class: "field-error", hidden: true });
  const go = h("button", { class: "btn btn-primary", type: "button", onclick: async () => {
    error.hidden = true;
    setBusy(go, true);
    try { done(await ctx.api.get(`/api/dev/requests/${encodeURIComponent(id)}?reveal=1&reason=${encodeURIComponent(input.value.trim())}`)); dlg.close(); } catch (e) { error.textContent = e.message; error.hidden = false; } finally { setBusy(go, false); }
  } }, "Show raw content");
  const dlg = openDialog({ title: "Show raw content", subtitle: "This can include customer names, amounts and phone numbers.",
    body: h("div", { class: "cx-stack" }, field({ label: "Why do you need it?", hint: "At least 8 characters. The reason and your name are recorded and cannot be edited.", control: input }), error),
    actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dlg.close() }, "Cancel"), go] });
  input.focus();
}
