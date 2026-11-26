// AI requests: every question the assistant answered on a shop computer, with what it replied, how long it took and what it cost.
// Staff may read the text (the Privacy page says so); each row opens a panel with everything recorded about that request.
import { h, head, load, table, kv, st, ms, usd, num, stamp } from "/admin/console.js";
import { openDialog, field } from "/common/lib.js";

const LIMIT = 50;
const CHANNELS = { all: "All channels", text: "Typed", voice: "Voice", form: "Entry form", explain: "Explain" };
const state = { shop: "", status: "all", channel: "all", from: "", to: "", q: "", page: 1 };      // kept while moving between pages of the console

const tone = (s) => (["error", "offline", "rejected"].includes(s) ? "bad" : s === "ok" ? "ok" : "");
const block = (text) => h("div", { class: "block" }, text);

export default async function ai(page, route, ctx) {
  const bar = h("form", { class: "cx-form", onsubmit: (e) => { e.preventDefault(); apply(); } }), results = h("div");
  page.append(head("AI requests", "Every question the assistant answered on a shop computer, and what it replied."), bar, results);
  let built = false;
  const controls = {};

  const query = () => {
    const q = new URLSearchParams({ limit: LIMIT });
    for (const [k, v] of Object.entries(state)) if (v && v !== "all" && !(k === "page" && v === 1)) q.set(k, v);
    return q;
  };

  function buildBar(meta) {
    built = true;
    const select = (key, options, label) => {
      const el = h("select", { class: "select", "aria-label": label, onchange: apply }, options.map(([value, text]) => h("option", { value, selected: state[key] === value }, text)));
      controls[key] = el;
      return field({ label, control: el });
    };
    const input = (key, label, props) => { const el = h("input", { class: "input", "aria-label": label, value: state[key], ...props }); controls[key] = el; return field({ label, control: el }); };
    const submit = h("button", { class: "btn btn-secondary", type: "submit" }, "Search");
    bar.replaceChildren(
      select("shop", [["", "All shops"], ...meta.shops.map((s) => [s.id, s.name])], "Shop"),
      select("status", [["all", "Any status"], ["problems", "Problems only"], ...meta.statuses.map((s) => [s, s])], "Status"),
      select("channel", Object.entries(CHANNELS), "Channel"),
      input("from", "From", { type: "date" }), input("to", "To", { type: "date" }),
      input("q", "Search question or reply", { type: "search", maxlength: 80, placeholder: "Words in the question or reply" }), h("div", { class: "field" }, submit));
  }

  function apply() {
    for (const [key, el] of Object.entries(controls)) state[key] = el.value;
    state.page = 1;
    refresh();
  }

  function render(data) {
    if (!built) buildBar(data);
    const first = (data.page - 1) * data.limit + 1, last = first + data.items.length - 1;
    const go = (to) => () => { state.page = to; refresh(); };
    const pager = h("div", { class: "cx-pager" }, h("span", null, data.total ? `${num(first)}-${num(last)} of ${num(data.total)}` : "No requests"),
      h("span", { class: "cx-row" }, h("button", { class: "btn btn-secondary btn-sm", type: "button", disabled: data.page <= 1, onclick: go(data.page - 1) }, "Newer"),
        h("button", { class: "btn btn-secondary btn-sm", type: "button", disabled: last >= data.total, onclick: go(data.page + 1) }, "Older")));
    return h("div", null, table([
      { label: "When", render: (r) => stamp(r.created_at, true) }, { label: "Shop", render: (r) => [r.shop, h("small", { class: "sub" }, r.tenant)] }, { label: "User", key: "user" },
      { label: "Channel", key: "channel" }, { label: "Question", wrap: true, render: (r) => r.question ?? "-" }, { label: "Reply", wrap: true, render: (r) => r.reply ?? "-" },
      { label: "Status", render: (r) => [st(r.status, tone(r.status)), r.corrected ? h("small", { class: "sub" }, "corrected") : null] }, { label: "Model", render: (r) => r.model ?? "-" },
      { label: "In", num: true, render: (r) => num(r.input_tokens) }, { label: "Out", num: true, render: (r) => num(r.output_tokens) }, { label: "Cost", num: true, render: (r) => usd(r.cost_usd) },
      { label: "TTFT", num: true, render: (r) => ms(r.ttft_ms) }, { label: "Total", num: true, render: (r) => ms(r.total_ms) }],
    data.items, { onRow: (r) => detail(r.id), empty: "No requests match. Questions appear here once a shop computer with AI access has answered them." }), pager);
  }

  function refresh() { return load(results, () => ctx.api.get(`/api/admin/ai/requests?${query()}`), render); }

  async function detail(id) {
    const host = h("div", { class: "cx-detail" }, h("p", { class: "cx-hint" }, "Loading..."));
    openDialog({ variant: "drawer", wide: true, title: "AI request", body: host });
    try {
      const d = await ctx.api.get(`/api/admin/ai/requests/${encodeURIComponent(id)}`), r = d.request;
      const calls = (rows, empty) => table([{ label: "Component", render: (c) => c.component ?? "proxy" }, { label: "Model", render: (c) => c.model ?? "-" }, { label: "Status", render: (c) => st(c.status, tone(c.status)) },
        { label: "In", num: true, render: (c) => num(c.input_tokens) }, { label: "Out", num: true, render: (c) => num(c.output_tokens) }, { label: "TTFT", num: true, render: (c) => ms(c.ttft_ms) },
        { label: "Total", num: true, render: (c) => ms(c.total_ms) }, { label: "Cost", num: true, render: (c) => usd(c.cost_usd) }, { label: "Error", wrap: true, render: (c) => c.error ?? "" }], rows, { empty });
      host.replaceChildren(
        h("h3", null, "Question"), block(r.query || r.transcript || "(no text stored)"),
        r.transcript && r.transcript !== r.query ? [h("h3", null, "Heard (speech to text)"), block(r.transcript)] : null,
        h("h3", null, "Reply"), block(r.output || "(no reply stored)"),
        r.interpretation ? [h("h3", null, "How it was understood"), block(r.interpretation)] : null,
        r.error ? [h("h3", null, "Error"), block(r.error)] : null,
        h("h3", null, "Request"), kv([["When", stamp(r.created_at, true)], ["Customer", d.tenant], ["Shop", d.shop], ["User", r.user_label ?? r.user_id], ["Channel", r.channel], ["Answered by", r.route],
          ["Status", st(r.status, tone(r.status))], ["Language", r.language], ["Model", r.model], ["Prompt version", r.prompt_version], ["Request id", h("span", { class: "mono" }, r.id)]]),
        h("h3", null, "Tokens and cost"), kv([["Input tokens", num(r.input_tokens)], ["Output tokens", num(r.output_tokens)], ["Cached tokens", num(r.cached_tokens)], ["Cost", usd(r.cost_usd)]]),
        h("h3", null, "Timings"), kv([["Time to first token", ms(r.ttft_ms)], ["Total", ms(r.total_ms)], ["Speech to text", ms(r.stt_ms)], ["Text to speech", ms(r.tts_ms)], ["Retries", num(r.retries)]]),
        h("h3", null, "Confirmation and feedback"), kv([["Asked to confirm", r.needed_confirmation ? "Yes" : "No"], ["Why", r.confirmation_reason], ["Corrected by the owner", r.user_corrected ? "Yes" : "No"], ["Feedback", r.feedback]]),
        h("h3", null, "Model calls"), calls(d.calls, "No model calls were reported for this request."),
        h("h3", null, "Raw model calls"), h("p", { class: "cx-hint" }, "What the server's AI proxy recorded for this customer around the same time (numbers only)."), calls(d.raw_calls, "None recorded in that window."));
    } catch (e) { host.replaceChildren(h("p", { class: "tbl-empty" }, e.message)); }
  }

  await refresh();
}
