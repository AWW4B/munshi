// The data layer for the shop app. Views never call endpoints directly; they call this.
//
// Three tiers, tried in order for every resource:
//   1. The real endpoint named in CONTRACT (once the backend builds it, the screen goes live with no UI change).
//   2. A bridge over the existing /api/ask catalogue queries, where one exists (real data from the shop computer).
//   3. Sample data from samples.js, only when the endpoint answers 404/405/501 and CONFIG.allowSample is true.
//      Every view marks tier-3 data with a "Preview" tag. Set CONFIG.allowSample = false to ship without samples.
//
// CONTRACT: endpoints the screens expect, all JSON, all authenticated, all scoped to the signed-in tenant.
//   GET  /api/customers                  -> { list: [{ id, name, phone, owed, credit_limit, due_0_30, due_31_60, due_over_60, last_sale_date, opted_out }] }
//   GET  /api/customers/{id}             -> { ledger: [{ date, kind, ref, debit, credit, balance }] }
//   POST /api/customers/{id}/credit-limit  { limit, pin }
//   GET  /api/reminders                  -> { items: [{ id, customer, amount, status, when, channel }] }
//   POST /api/reminders                    { customer_id, message, send_at | null }
//   GET  /api/entries?kind=sales|purchases|payments|expenses -> { items: [{ id, date, party, detail, total, paid, status, by, via }] }
//   POST /api/entries/draft                { text } or { fields } -> { id, kind, party, lines, total, spoken, confidence }
//   POST /api/entries/{id}/confirm | /api/entries/{id}/undo
//   GET  /api/approvals                  -> { items: [{ id, by, text, party, detail, amount, limit, when }] }
//   POST /api/approvals/{id}               { decision: "approve" | "reject" }
//   GET  /api/stock                      -> { items: [{ id, name, sku, category, unit, quantity, low_stock_level, price, next_expiry, batches }] }
//   POST /api/stock/adjust                 { product_id, change, reason }
//   GET  /api/reports?period=            -> { sales, topProducts, daily, slow, insights }
//   POST /api/explain { topic, text, language } -> { text }   (501 when no AI model is configured)
//   GET  /api/today -> { sales, receivable, lowStock, expiring, customers, approvals, setup }   GET /api/setup -> { steps }
//   POST /api/pin { pin, current_pin? }   POST /api/ask/voice (multipart audio)   POST /api/feedback { request_id, kind }
//   POST /api/team/join (public)   GET /api/memory  POST /api/memory  POST /api/memory/{id}/confirm|forget
//   POST /api/import/preview (multipart) -> { file, found, mapping, issues }   POST /api/import/commit
//   POST /api/scan (multipart image)     -> { draft_id, page, rows }   confirm all or some lines: POST /api/entries/{draft_id}/confirm { keep }
//   GET|POST /api/pos-discovery/permission  owner consent before any POS schema discovery can run
//   GET|POST /api/settings  GET /api/team  POST /api/team/invite  GET /api/activity  GET /api/plan  GET /api/connections
//   POST /api/data/export  POST /api/data/delete
// POST /api/ask may also return { kind: "draft", draft } when a spoken sentence is a transaction, not a question.
import { isUnavailable } from "/common/api.js";
import { t, getLang } from "/common/i18n.js";
import { toast, downloadText } from "/common/lib.js";
import * as S from "/common/samples.js";

export const CONFIG = { allowSample: true };

// Questions the app asks on the owner's behalf to fill screens. They are hidden from "recent questions".
export const Q = {
  salesToday: "Sales today",
  receivables: "Total receivables",
  low: "Low stock",
  expiring: "Expiring soon",
  ageing: "Udhaar ageing",
  top: "Top products",
  thisMonth: "Sales this month",
  lastMonth: "Sales last month",
};
export const SYSTEM_QUESTIONS = new Set(Object.values(Q));

const SAMPLE_FLAG = "munshi.sample";
const ENTRY_WORDS = /(udhaar|udhar|diye|diya|liye|khareed|kharid|becha|bech|mila|received|paid|payment|carton|dozen|kharcha|expense|sold|bought)/i;
const num = (v) => (typeof v === "number" ? v : Number(v) || 0);
const rowsAsObjects = (res) => res.rows.map((r) => Object.fromEntries(res.columns.map((c, i) => [c, r[i]])));

export function createData(api, getMe) {
  // The conversation continues across questions, and a confirmation card waits for its answer (docs/blueprint/03 section 2.1).
  let threadId = null;
  let pendingConfirm = null;
  // Endpoints that answered "not built yet" are remembered for the session, so the console stays quiet.
  const GONE_KEY = "munshi.gone";
  const gone = new Set((() => { try { return JSON.parse(sessionStorage.getItem(GONE_KEY) || "[]"); } catch { return []; } })());
  const markGone = (key) => { gone.add(key); try { sessionStorage.setItem(GONE_KEY, JSON.stringify([...gone])); } catch { /* ignore */ } };
  const sampleOn = () => { try { return sessionStorage.getItem(SAMPLE_FLAG) === "1"; } catch { return false; } };

  async function tryGet(path) {
    const key = path.split("?")[0];
    if (gone.has(key)) return { ok: false };
    try { return { ok: true, data: await api.get(path) }; }
    catch (e) { if (isUnavailable(e)) { markGone(key); return { ok: false }; } throw e; }
  }

  /** The tiered lookup described at the top of this file. */
  async function resolve(path, { bridge, sample }) {
    if (sampleOn()) return { data: await sample(), preview: true };
    if (path) { const r = await tryGet(path); if (r.ok) return { data: r.data, preview: false }; }
    if (bridge) return { data: await bridge(), preview: false };
    if (CONFIG.allowSample) return { data: await sample(), preview: true };
    throw Object.assign(new Error(t("This is not available yet.")), { status: 501 });
  }

  /** Writes. Until the endpoint exists the change is simulated and the caller is told it was a preview. */
  async function mutate(path, body, simulate = () => ({})) {
    if (!sampleOn()) {
      const key = path.replace(/\/[^/]+(?=\/(confirm|undo|credit-limit)$)/, "/:id");
      if (!gone.has(key)) {
        try { return { ok: true, preview: false, data: await api.post(path, body) }; }
        catch (e) { if (!isUnavailable(e)) throw e; markGone(key); }
      }
    }
    if (!sampleOn() && !CONFIG.allowSample) throw Object.assign(new Error(t("This is not available yet.")), { status: 501 });
    return { ok: true, preview: true, data: await simulate() };
  }

  /** Like mutate, for a file. Until the endpoint exists (or its feature is not configured) the result is a labelled sample. */
  async function mutateUpload(path, file, simulate, options) {
    let notConfigured = null;   // the server's own reason, when the route exists but the feature is not set up ("needs the AI assistant...")
    if (!sampleOn() && !gone.has(path)) {
      try { return { ok: true, preview: false, data: await api.upload(path, file, options) }; }
      catch (e) {
        if (!isUnavailable(e)) throw e;
        if (e.json) notConfigured = e.message; else markGone(path);   // a missing route stays missing; a feature that is not configured is asked about each time
      }
    }
    if (!sampleOn() && !CONFIG.allowSample) throw Object.assign(new Error(notConfigured ?? t("This is not available yet.")), { status: 501 });
    return { ok: true, preview: true, data: await simulate() };
  }

  /* Catalogue answers, cached for ten minutes so a screen refresh does not spend the owner's question quota. */
  async function askRows(question, ttl = 10 * 60_000) {
    const key = `munshi.q:${question}`;
    try {
      const hit = JSON.parse(sessionStorage.getItem(key) || "null");
      if (hit && Date.now() - hit.at < ttl) return hit.value;
    } catch { /* ignore */ }
    const res = await api.post("/api/ask", { question });
    const value = res.kind === "result" ? res : { columns: [], rows: [], truncated: false, column_types: [] };
    try { sessionStorage.setItem(key, JSON.stringify({ at: Date.now(), value })); } catch { /* ignore */ }
    return value;
  }
  const resetConversation = () => { threadId = null; pendingConfirm = null; };
  const clearCache = () => { resetConversation(); try { for (const k of Object.keys(sessionStorage)) if (k.startsWith("munshi.q:")) sessionStorage.removeItem(k); } catch { /* ignore */ } };

  const mapCustomers = (res) => rowsAsObjects(res).map((r) => ({
    id: r.customer_name, name: r.customer_name, phone: null, credit_limit: null, last_sale_date: null, opted_out: false,
    owed: num(r.balance_due), due_0_30: num(r.due_0_30), due_31_60: num(r.due_31_60), due_over_60: num(r.due_over_60),
  }));

  const localSettings = () => { try { return JSON.parse(localStorage.getItem("munshi.preview.settings") || "{}"); } catch { return {}; } };

  return {
    sampleOn,
    setSample(on) { try { on ? sessionStorage.setItem(SAMPLE_FLAG, "1") : sessionStorage.removeItem(SAMPLE_FLAG); } catch { /* ignore */ } clearCache(); },
    clearCache,
    resolve, mutate,

    /* ---------- Asking ---------- */
    async ask(question, shopId, opts = {}) {
      const body = { question, ...(shopId ? { shop_id: shopId } : {}), ...(threadId ? { thread_id: threadId } : {}), ...(opts.sttConfidence ? { stt_confidence: opts.sttConfidence } : {}) };
      // Typing something new while a "did you mean...?" card is open means the owner is correcting it.
      if (pendingConfirm && question) { body.confirm_token = pendingConfirm; body.confirm = false; }
      pendingConfirm = null;
      return this._ask(await api.post("/api/ask", body), question);
    },
    /** The owner pressed Yes on a confirmation card: run exactly what was understood. */
    async confirmAsk(token, shopId) {
      pendingConfirm = null;
      return this._ask(await api.post("/api/ask", { question: "", confirm_token: token, confirm: true, ...(threadId ? { thread_id: threadId } : {}), ...(shopId ? { shop_id: shopId } : {}) }), "");
    },
    /** A recording, sent whole: the server transcribes it and keeps the recogniser's own confidence. */
    async askVoice(blob, shopId) {
      const res = await api.upload("/api/ask/voice", new File([blob], "speech", { type: blob.type }), { field: "audio", maxBytes: 10 * 1024 * 1024 });
      return this._ask(res, "");
    },
    async _ask(res, question) {
      if (res.thread_id) threadId = res.thread_id;
      if (res.kind === "confirm") pendingConfirm = res.confirm_token;
      // Older servers do not classify sentences; only then does the app guess that a sentence with a number is a transaction.
      if (!res.request_id && res.kind === "message" && question && ENTRY_WORDS.test(question) && /\d/.test(question)) {
        const draft = await this.draftEntry(question);
        return { kind: "draft", draft: draft.data, preview: draft.preview, answer: draft.data.spoken };
      }
      return { ...res, preview: false };
    },
    feedback(requestId, kind, detail) { return api.post("/api/feedback", { request_id: requestId, kind, detail }); },
    async history() {
      const items = await api.get("/api/history");
      return items.filter((i) => !SYSTEM_QUESTIONS.has(i.question));
    },
    draftEntry(input) {
      const spoken = typeof input === "string";
      return mutate("/api/entries/draft", spoken ? { text: input } : { fields: input }, () => (spoken ? S.sampleDraft(input) : S.draftFromFields(input)));
    },
    confirmDraft(id) { return mutate(`/api/entries/${id}/confirm`, {}); },
    undoEntry(id) { return mutate(`/api/entries/${id}/undo`, {}); },
    async explain(topic, text) {
      if (!sampleOn() && text && !gone.has("/api/explain")) {
        try { return { data: await api.post("/api/explain", { topic, text, language: getLang() }), preview: false }; }
        catch (e) { if (!isUnavailable(e)) throw e; markGone("/api/explain"); }   // 501: no AI model configured, so the sentence is read out as it is
      }
      return resolve(null, { bridge: text ? async () => ({ text }) : null, sample: async () => ({ text: S.explain(topic) }) });
    },

    /* ---------- Today ---------- */
    async today() {
      if (!sampleOn()) {
        const live = await tryGet("/api/today");
        if (live.ok) return { data: { ...live.data, approvals: { ...live.data.approvals, preview: false }, setup: { ...live.data.setup, preview: false } }, preview: false };
      }
      const me = getMe();
      const core = sampleOn() ? null : await Promise.all([askRows(Q.salesToday), askRows(Q.receivables), askRows(Q.low), askRows(Q.expiring), askRows(Q.ageing)]);
      const approvals = await resolve("/api/approvals", { sample: async () => ({ items: S.approvals() }) });
      const setupOnline = me.shops?.[0]?.online ?? false;
      const setup = await resolve("/api/setup", { sample: async () => ({ steps: S.setupSteps(setupOnline) }) });
      let data;
      if (core) {
        const [s, r, l, e, c] = core;
        const sales = rowsAsObjects(s)[0] ?? {};
        const rec = rowsAsObjects(r)[0] ?? {};
        data = {
          sales: { total: num(sales.total_sales), count: num(sales.number_of_sales), credit: num(sales.on_credit) },
          receivable: { total: num(rec.total_owed), over60: num(rec.owed_over_60_days) },
          lowStock: { count: l.rows.length, items: rowsAsObjects(l).slice(0, 5) },
          expiring: { count: e.rows.length, items: rowsAsObjects(e).slice(0, 5) },
          customers: mapCustomers(c),
        };
      } else {
        const customers = S.customers();
        const stock = S.stockAll();
        data = {
          sales: { total: 248600, count: 31, credit: 96200 },
          receivable: { total: customers.reduce((a, c) => a + c.owed, 0), over60: customers.reduce((a, c) => a + c.due_over_60, 0) },
          lowStock: { count: stock.filter((p) => p.quantity <= p.low_stock_level).length, items: [] },
          expiring: { count: 4, items: [] },
          customers,
        };
      }
      return { data: { ...data, approvals: { items: approvals.data.items, preview: approvals.preview }, setup: { steps: setup.data.steps, preview: setup.preview } }, preview: !core };
    },

    /* ---------- Customers ---------- */
    customers() {
      return resolve("/api/customers", {
        bridge: async () => ({ list: mapCustomers(await askRows(Q.ageing)), partial: true }),
        sample: async () => ({ list: S.customers(), partial: false }),
      });
    },
    customerLedger(id) { return resolve(`/api/customers/${encodeURIComponent(id)}`, { sample: async () => ({ ledger: S.customerLedger(id) }) }); },
    setCreditLimit(id, limit, pin) { return mutate(`/api/customers/${encodeURIComponent(id)}/credit-limit`, { limit, pin }); },
    reminders() { return resolve("/api/reminders", { sample: async () => ({ items: S.reminders() }) }); },
    sendReminder(customer, message, sendAt) { return mutate("/api/reminders", { customer_id: customer.id, message, send_at: sendAt }); },

    /* ---------- Money ---------- */
    entries(kind) { return resolve(`/api/entries?kind=${kind}`, { sample: async () => ({ items: S.entries(kind) }) }); },
    approvals() { return resolve("/api/approvals", { sample: async () => ({ items: S.approvals() }) }); },
    decide(id, decision) { return mutate(`/api/approvals/${id}`, { decision }); },

    /* ---------- Stock ---------- */
    async stock() {
      if (!sampleOn()) {
        const live = await tryGet("/api/stock");
        if (live.ok) return { low: { rows: live.data.low.rows, preview: false }, expiring: { rows: live.data.expiring.rows, preview: false }, all: { items: live.data.items, preview: false } };
      }
      const [low, expiring] = sampleOn() ? [null, null] : await Promise.all([askRows(Q.low), askRows(Q.expiring)]);
      const all = await resolve("/api/stock", { sample: async () => ({ items: S.stockAll() }) });
      const sample = S.stockAll();
      return {
        low: low ? { rows: rowsAsObjects(low), preview: false } : { rows: sample.filter((p) => p.quantity <= p.low_stock_level).map((p) => ({ product_name: p.name, unit_name: p.unit, quantity: p.quantity, low_stock_level: p.low_stock_level })), preview: true },
        expiring: expiring ? { rows: rowsAsObjects(expiring), preview: false } : { rows: sample.slice(0, 4).map((p) => ({ product_name: p.name, expiry_date: p.next_expiry, days_to_expiry: Math.round((new Date(p.next_expiry) - Date.now()) / 86400000), quantity_left: p.batches[0].left })), preview: true },
        all: { items: all.data.items, preview: all.preview },
      };
    },
    adjustStock(productId, change, reason) { return mutate("/api/stock/adjust", { product_id: productId, change, reason }); },

    /* ---------- Reports ---------- */
    async reports(period) {
      if (!sampleOn()) {
        const real = await tryGet(`/api/reports?period=${period}`);
        if (real.ok) { const r = real.data; return { preview: false, sales: r.sales, topProducts: r.topProducts, extras: { daily: r.daily, slow: r.slow, insights: r.insights, preview: false } }; }
      }
      const live = !sampleOn();
      const [cur, prev, top] = live ? await Promise.all([askRows(period === "last" ? Q.lastMonth : Q.thisMonth), (period === "last" ? null : askRows(Q.lastMonth)), askRows(Q.top)]) : [null, null, null];
      const extras = await resolve("/api/reports", { sample: async () => ({ daily: S.salesByDay(), slow: S.slowMovers(), insights: S.insights() }) });
      const c = cur ? rowsAsObjects(cur)[0] ?? {} : { total_sales: 3184000, number_of_sales: 402, on_credit: 912000 };
      const p = prev ? rowsAsObjects(prev)[0] ?? {} : { total_sales: 3620000 };
      return {
        preview: !live,
        sales: { current: num(c.total_sales), previous: period === "last" ? null : num(p.total_sales), count: num(c.number_of_sales), credit: num(c.on_credit) },
        topProducts: top ? rowsAsObjects(top).map((r) => ({ name: r.product_name, value: num(r.sales_value), quantity: num(r.quantity_sold) })) : [
          { name: "Panadol 500mg", value: 482000, quantity: 402 }, { name: "Augmentin 625", value: 391000, quantity: 75 }, { name: "Surgical gloves", value: 244000, quantity: 271 }, { name: "ORS sachets", value: 168000, quantity: 20 }, { name: "Brufen 400", value: 151000, quantity: 28 },
        ],
        extras: { ...extras.data, preview: extras.preview },
      };
    },

    /* ---------- Add data ---------- */
    importPreview(file) { return mutateUpload("/api/import/preview", file, () => S.importPreview(file.name)); },
    importCommit() { return mutate("/api/import/commit", {}); },
    scanBill(file) { return mutateUpload("/api/scan", file, () => S.scanDraft(), { maxBytes: 4 * 1024 * 1024 }); },
    /** Save the lines the owner kept from a scanned page (all of them when keep is omitted). */
    confirmScan(draftId, keep) { return mutate(`/api/entries/${draftId}/confirm`, keep ? { keep } : {}); },
    posDiscoveryPermission() {
      return resolve("/api/pos-discovery/permission", { sample: async () => ({ allowed: false, scope: "schema_only", granted_at: null, granted_by: null, revoked_at: null, revoked_by: null }) });
    },
    setPosDiscoveryPermission(allow) {
      return mutate("/api/pos-discovery/permission", { allow }, () => ({ ok: true, allowed: Boolean(allow), scope: "schema_only" }));
    },

    /* ---------- Settings ---------- */
    async settings() {
      const r = await resolve("/api/settings", { sample: async () => ({ ...S.settings(), ...localSettings() }) });
      return r;
    },
    saveSettings(patch) {
      return mutate("/api/settings", patch, () => {
        try { localStorage.setItem("munshi.preview.settings", JSON.stringify({ ...localSettings(), ...patch })); } catch { /* ignore */ }
        return patch;
      });
    },
    team() { return resolve("/api/team", { sample: async () => ({ items: S.team() }) }); },
    invite(phone, role) { return mutate("/api/team/invite", { phone, role }); },
    setPin(pin, currentPin) { return mutate("/api/pin", { pin, ...(currentPin ? { current_pin: currentPin } : {}) }, () => { try { localStorage.setItem("munshi.preview.settings", JSON.stringify({ ...localSettings(), pinSet: true })); } catch { /* ignore */ } return {}; }); },
    async activity() {
      return resolve("/api/activity", {
        bridge: async () => {
          const me = getMe();
          const items = await this.history();
          return { items: items.map((i, n) => ({ id: `h${n}`, at: i.created_at, who: me.username, kind: "question", text: `${t("Asked")}: ${i.question}`, confirmed: "-", model: "-" })), partial: true };
        },
        sample: async () => ({ items: S.activity() }),
      });
    },
    plan() { return resolve("/api/plan", { sample: async () => S.plan() }); },
    async connections() {
      const me = getMe();
      const r = await resolve("/api/connections", { sample: async () => S.connections() });
      const shop = me.shops?.[0];
      return { ...r.data, shopComputer: { name: shop?.name ?? "-", online: Boolean(shop?.online) }, preview: r.preview };
    },
    async exportData() {
      const r = await mutate("/api/data/export", {});
      if (!r.preview) downloadText("munshi-export.json", JSON.stringify(r.data, null, 2), "application/json");
      return r;
    },
    deleteData(pin) { return mutate("/api/data/delete", { pin }); },
  };
}

/** One consistent way to tell the user whether a change really happened. */
export function resultToast(result, doneMessage, previewMessage) {
  if (result.preview) toast(previewMessage ?? `${t("Preview only")}: ${t("nothing was saved.")}`);
  else toast(doneMessage);
}
