import { h, icon, head, load, table, statusTag, rangeControl, ms, usd, num, stamp, shortId } from "../ui.js";
import { go, openDialog, field, setBusy } from "/common/lib.js";

const PAGE = 50;
const FILTERS = ["status", "language", "channel", "model", "user", "tenant"];
let state = { page: 0, q: "", status: "", language: "", channel: "", model: "", user: "", tenant: "" };

export default async function requests(page, route, ctx) {
  const list = h("div");
  const params = () => Object.fromEntries(Object.entries({ ...Object.fromEntries(FILTERS.map((k) => [k, state[k]])), q: state.q, page: state.page, page_size: PAGE }).filter(([, v]) => v !== "" && v != null));

  const text = (key, placeholder, cls = "") => h("input", { class: `input ${cls}`, value: state[key], placeholder, "aria-label": placeholder, maxlength: 100, onchange: (e) => { state[key] = e.target.value.trim(); state.page = 0; refresh(); } });
  const choice = (key, label, options) => h("div", { class: "select-wrap" }, h("select", { class: "select", "aria-label": label, onchange: (e) => { state[key] = e.target.value; state.page = 0; refresh(); } },
    [["", label], ...options].map(([v, l]) => h("option", { value: v, selected: v === state[key] }, l))), icon("chevron-down", 16));

  const filters = h("div", { class: "dev-filters" },
    text("q", "Search question text", "search"),
    choice("status", "Any status", [["ok", "ok"], ["confirm", "confirm"], ["error", "error"], ["offline", "offline"]]),
    choice("language", "Any language", [["ur", "Urdu"], ["en", "English"], ["pa", "Punjabi"], ["ps", "Pashto"]]),
    choice("channel", "Any channel", [["text", "text"], ["voice", "voice"], ["whatsapp", "whatsapp"]]),
    text("model", "Model"), text("user", "User id"), text("tenant", "Shop id"),
    h("button", { class: "btn btn-quiet btn-sm", type: "button", onclick: () => { state = { page: 0, q: "", status: "", language: "", channel: "", model: "", user: "", tenant: "" }; go("requests", { replace: true }); } }, "Clear"));

  page.append(head({ title: "Requests", subtitle: "Every assistant request. Text is redacted; metadata is exact.", tools: rangeControl(ctx, route) }), filters, list);

  async function refresh() {
    await load(list, () => ctx.get("/api/dev/requests", params()), (data) => {
      const pages = Math.max(1, Math.ceil(data.total / PAGE));
      const pager = h("div", { class: "dev-pager" }, h("span", null, `${num(data.total)} requests · page ${data.page + 1} of ${pages}`),
        h("span", { class: "dev-tools" },
          h("button", { class: "btn btn-secondary btn-sm", type: "button", disabled: data.page === 0, onclick: () => { state.page--; refresh(); } }, "Previous"),
          h("button", { class: "btn btn-secondary btn-sm", type: "button", disabled: data.page + 1 >= pages, onclick: () => { state.page++; refresh(); } }, "Next")));
      return h("div", null, table([
        { label: "When", render: (r) => stamp(r.created_at) }, { label: "Request", mono: true, render: (r) => shortId(r.id) },
        { label: "Question", wrap: true, render: (r) => r.query || h("span", { class: "faint" }, "(no text kept)") },
        { label: "Lang", key: "language" }, { label: "Channel", key: "channel" }, { label: "Status", render: (r) => statusTag(r.status) },
        { label: "Model", mono: true, key: "model" }, { label: "Total", num: true, render: (r) => ms(r.total_ms) }, { label: "Tokens", num: true, render: (r) => num((r.input_tokens ?? 0) + (r.output_tokens ?? 0)) }],
      data.items, { onRow: (r) => go(`requests/${r.id}`), empty: "No requests match." }), pager);
    });
  }

  let closeDrawer = null;
  const openFromRoute = (id) => { closeDrawer?.(); closeDrawer = id ? detail(id, ctx) : null; };
  await refresh();
  openFromRoute(route.segments[1]);
  return () => closeDrawer?.(true);
}

/** The detail drawer. Redacted by default; an admin can reveal raw content by giving a reason, which is written to the audit log. */
function detail(id, ctx, { reveal } = {}) {
  const body = h("div");
  let closing = false;
  const drawer = openDialog({ title: `Request ${shortId(id)}`, body, variant: "drawer", onClose: () => { if (!closing) go("requests", { replace: true }); } });
  const build = (r) => {
    const tokens = (r.input_tokens ?? 0) + (r.output_tokens ?? 0);
    const kv = (rows) => h("dl", { class: "kv" }, rows.filter(([, v]) => v != null && v !== "").flatMap(([k, v]) => [h("dt", null, k), h("dd", null, v)]));
    const block = (title, value) => value ? h("div", null, h("h4", null, title), h("div", { class: "textblock" }, value)) : null;
    const conf = (v) => (v == null ? null : v.toFixed(2));
    return h("div", { class: "stack" },
      r.revealed ? h("p", { class: "dev-note" }, "Raw content is shown. This view was recorded in the audit log.") : h("p", { class: "dev-note" }, `Text is redacted (phones, ID numbers, emails, card numbers, secrets). Stored content mode: ${r.content_mode}.`),
      kv([["Status", statusTag(r.status)], ["When", stamp(r.created_at)], ["Shop", r.tenant_id], ["User", r.user_id], ["Thread", r.thread_id], ["Channel", r.channel], ["Language", r.language],
        ["Model", `${r.provider ?? "-"} / ${r.model ?? "-"}`], ["Temperature", r.config.temperature], ["Prompt version", r.config.prompt_version],
        ["Total", ms(r.total_ms)], ["First token", ms(r.ttft_ms)], ["Tokens", `${num(r.input_tokens)} in · ${num(r.output_tokens)} out (${num(tokens)})`], ["Cost", usd(r.cost_usd)], ["Retries", r.retries]]),
      h("h4", null, "Confidence"),
      kv([["Speech to text", conf(r.stt_confidence)], ["Language", conf(r.language_confidence)], ["Interpretation", conf(r.interpretation_confidence)], ["Translation", conf(r.translation_confidence)],
        ["Asked to confirm", r.needed_confirmation ? `Yes: ${r.confirmation_reason ?? ""}` : "No"], ["Corrected by user", r.user_corrected ? "Yes" : "No"], ["Feedback", r.feedback]]),
      h("h4", null, "Model calls"),
      r.calls.length ? h("ol", { class: "timeline" }, r.calls.map((c) => h("li", { class: c.status === "error" ? "err" : "" },
        h("b", null, c.component), h("span", null, `${c.provider}/${c.model} · ${num(c.input_tokens)} in${c.cached_tokens ? ` (${num(c.cached_tokens)} cached)` : ""} · ${num(c.output_tokens)} out${c.reasoning_tokens ? ` (${num(c.reasoning_tokens)} reasoning)` : ""}${c.retries ? ` · ${c.retries} retries` : ""}${c.error ? ` · ${c.error}` : ""}`), h("span", { class: "mono" }, ms(c.total_ms))))) : h("p", { class: "dev-note" }, "No model call (answered without one)."),
      traceSections(r.trace),
      block("Transcript", r.transcript), block("Question", r.query), block("Interpretation", r.interpretation), block("Answer", r.output), block("Error", r.error),
      r.revealed && r.memory_items?.length ? h("div", null, h("h4", null, "Memory used"), h("ul", null, r.memory_items.map((m) => h("li", null, `${m.layer}: ${m.content}`)))) : (r.memory_used?.length ? h("p", { class: "faint" }, `${r.memory_used.length} memory item(s) used.`) : null),
      ctx.rank >= 2 && !r.revealed ? h("button", { class: "btn btn-secondary", type: "button", onclick: () => askReason(id, ctx, (full) => body.replaceChildren(build(full))) }, icon("eye", 16), "Show raw content") : null);
  };
  load(body, () => ctx.api.get(`/api/dev/requests/${encodeURIComponent(id)}`), build);
  return (quiet) => { closing = Boolean(quiet); drawer.close(); };
}

/** What the model was given and what changed, as stored for this request (redacted unless an admin revealed it). */
function traceSections(trace) {
  if (!trace) return null;
  const parts = [];
  const pre = (text) => h("div", { class: "textblock" }, text ?? h("span", { class: "faint" }, "(not stored in this privacy mode)"));
  if (trace.context) {
    const layers = Object.entries(trace.context.by_layer);
    parts.push(h("h4", null, `Memory given to the model (${num(trace.context.used_tokens)} of ${num(trace.context.budget_tokens)} tokens)`),
      layers.length ? h("div", { class: "stack" }, layers.map(([layer, lines]) => h("div", null, h("b", null, `${layer} (${lines.length})`),
        h("ul", null, lines.map((l) => h("li", null, `${l.text ?? "(not stored)"}${l.item_id ? `  [${l.item_id.slice(0, 12)} v${l.item_version}]` : ""}`)))))) : h("p", { class: "dev-note" }, "No memory was attached."));
  }
  if (trace.prompts?.length) parts.push(h("h4", null, "Prompts sent"), ...trace.prompts.map((p) => h("details", null, h("summary", null, `${p.component} · ${p.model} · temperature ${p.params.temperature ?? "-"}`),
    h("p", { class: "faint" }, "Messages"), pre(typeof p.messages === "string" ? p.messages : null), h("p", { class: "faint" }, "Reply"), pre(p.response))));
  if (trace.tool_calls?.length) parts.push(h("h4", null, "Questions to the shop computer"), h("ul", null, trace.tool_calls.map((t) => h("li", null, `${t.dataset ?? t.kind}: ${t.status}${t.row_count != null ? `, ${t.row_count} rows` : ""}${t.elapsed_ms != null ? `, ${ms(t.elapsed_ms)}` : ""}${t.spec ? ` · ${t.spec}` : ""}`))));
  if (trace.memory_events?.length) parts.push(h("h4", null, "Memory changed by this request"), h("ul", null, trace.memory_events.map((e) => h("li", null,
    `${e.layer} ${e.op}${e.version_after ? ` v${e.version_before ?? 0}→v${e.version_after}` : ""} by ${e.actor}: ${e.before ? `"${e.before}" → ` : ""}${e.after != null ? `"${e.after}"` : "(cleared)"}${e.reason ? ` (${e.reason})` : ""}`))));
  if (trace.timings?.length) parts.push(h("h4", null, "Stage timings"), h("p", null, trace.timings.map((t) => `${t.stage.replace("_ms", "")} ${ms(t.duration_ms)}`).join(" · ")));
  return parts.length ? h("div", { class: "stack" }, parts) : null;
}

function askReason(id, ctx, done) {
  const input = h("input", { class: "input", maxlength: 200, placeholder: "For example: investigating wrong-amount report from shop" });
  const error = h("p", { class: "field-error", hidden: true });
  const go_ = h("button", { class: "btn btn-primary", type: "button", onclick: async () => {
    error.hidden = true;
    setBusy(go_, true);
    try {
      done(await ctx.api.get(`/api/dev/requests/${encodeURIComponent(id)}?reveal=1&reason=${encodeURIComponent(input.value.trim())}`));
      dialog.close();
    } catch (e) { error.textContent = e.message; error.hidden = false; } finally { setBusy(go_, false); }
  } }, "Show raw content");
  const dialog = openDialog({ title: "Show raw content", subtitle: "This can include customer names, amounts and phone numbers.", body: h("div", null, field({ label: "Why do you need it?", hint: "At least 8 characters. The reason and your name are recorded and cannot be edited.", control: input }), error),
    actions: [h("button", { class: "btn btn-secondary", type: "button", onclick: () => dialog.close() }, "Cancel"), go_] });
  input.focus();
}
