// The data layer for the shop app. Views never call endpoints directly; they call this.
//
// Real screens show only the shop's own data. When something cannot be read, the error reaches the screen, which shows an honest
// state (shop computer offline, not set up, not allowed) with the next step. Nothing is ever filled in with samples.
//
// Demo mode is the one exception: a separate, clearly bannered mode the owner turns on deliberately (and only where the server
// allows sample data at all). In demo mode every read and write uses samples.js and nothing reaches the server.
//
// Endpoints, all JSON, all authenticated, all scoped to the signed-in tenant:
//   GET  /api/status                     -> { shopComputer: { online }, approvals, phonesWaiting, checkedAt }
//   GET  /api/today                      -> { pos, sales, receivable, lowStock, expiring, customers, approvals, setup }  (POS sections null when it is down)
//   GET  /api/daybook?date=              -> { date, in, out, totals, partial, pos }
//   GET  /api/customers                  -> { list, partial, pos }      GET /api/customers/{id} -> { ledger, partial, pos }
//   POST /api/customers/{id}/credit-limit  { limit, pin }
//   GET  /api/reminders  POST /api/reminders
//   GET  /api/entries?kind=sales|purchases|payments|expenses -> { items }
//   POST /api/entries/draft { text } | { fields }   POST /api/entries/{id}/confirm | /undo
//   GET  /api/approvals  POST /api/approvals/{id} { decision }
//   GET  /api/stock  POST /api/stock/adjust
//   GET  /api/reports?period=this|last   -> { sales: { current, previous, sameDaysPrevious, daysSoFar, count, credit }, topProducts, daily, slow, insights }
//   POST /api/explain (501 when no AI model is configured: the sentence is then read out as written)
//   GET|POST /api/settings  POST /api/pin  GET /api/team  POST /api/team/invite  POST /api/team/join (public)
//   GET /api/activity  GET /api/plan  GET /api/connections  POST /api/data/export  POST /api/data/delete
//   POST /api/import/preview  POST /api/import/commit  POST /api/scan  GET|POST /api/pos-discovery/permission
import { isUnavailable } from "/common/api.js";
import { getLang } from "/common/i18n.js";
import { toast, downloadText } from "/common/lib.js";
import { t } from "/common/i18n.js";
import * as S from "/common/samples.js";

export const CONFIG = { allowSample: true };

// Questions older versions of the app asked on the owner's behalf. They are hidden from "recent questions".
const SYSTEM_QUESTIONS = new Set(["Sales today", "Total receivables", "Low stock", "Expiring soon", "Udhaar ageing", "Top products", "Sales this month", "Sales last month"]);

const DEMO_FLAG = "munshi.sample";
const ENTRY_WORDS = /(udhaar|udhar|diye|diya|liye|khareed|kharid|becha|bech|mila|received|paid|payment|carton|dozen|kharcha|expense|sold|bought)/i;

export function createData(api) {
  // The conversation continues across questions, and a confirmation card waits for its answer (docs/blueprint/03 section 2.1).
  let threadId = null;
  let pendingConfirm = null;
  const sampleOn = () => { try { return CONFIG.allowSample && sessionStorage.getItem(DEMO_FLAG) === "1"; } catch { return false; } };

  /** A read: the server's answer, or (in demo mode only) the sample. */
  async function resolve(path, sample) {
    if (sampleOn()) return { data: await sample(), preview: true };
    return { data: await api.get(path), preview: false };
  }

  /** A write: the server's answer, or (in demo mode only) a simulated one that the caller labels "Demo: nothing was saved". */
  async function mutate(path, body, simulate = () => ({})) {
    if (sampleOn()) return { ok: true, preview: true, data: await simulate() };
    return { ok: true, preview: false, data: await api.post(path, body) };
  }

  async function mutateUpload(path, file, simulate, options) {
    if (sampleOn()) return { ok: true, preview: true, data: await simulate() };
    return { ok: true, preview: false, data: await api.upload(path, file, options) };
  }

  const resetConversation = () => { threadId = null; pendingConfirm = null; };
  const clearCache = () => resetConversation();
  const localSettings = () => { try { return JSON.parse(localStorage.getItem("munshi.preview.settings") || "{}"); } catch { return {}; } };

  return {
    sampleOn,
    demoAllowed: () => CONFIG.allowSample,
    setSample(on) { try { on ? sessionStorage.setItem(DEMO_FLAG, "1") : sessionStorage.removeItem(DEMO_FLAG); } catch { /* ignore */ } clearCache(); },
    clearCache,
    resolve, mutate,

    /* ---------- Status ---------- */
    status() {
      return resolve("/api/status", async () => ({ shopComputer: { online: true }, approvals: S.approvals().length, phonesWaiting: 0, checkedAt: Date.now() / 1000 }));
    },

    /* ---------- Asking ---------- */
    async ask(question, shopId, opts = {}) {
      if (sampleOn()) return { kind: "message", answer: t("Demo mode cannot answer questions. Turn off the demo to ask your own books."), preview: true };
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
    async askVoice(blob) {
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
      if (sampleOn()) return [];
      const items = await api.get("/api/history");
      return items.filter((i) => !SYSTEM_QUESTIONS.has(i.question));
    },
    draftEntry(input) {
      const spoken = typeof input === "string";
      return mutate("/api/entries/draft", spoken ? { text: input } : { fields: input }, () => (spoken ? S.sampleDraft(input) : S.draftFromFields(input)));
    },
    confirmDraft(id) { return mutate(`/api/entries/${id}/confirm`, {}); },
    undoEntry(id) { return mutate(`/api/entries/${id}/undo`, {}); },
    /** Re-says a sentence more simply. Without an AI model (501) the sentence is read out as written. */
    async explain(topic, text) {
      if (sampleOn()) return { data: { text: S.explain(topic) }, preview: true };
      try { return { data: await api.post("/api/explain", { topic, text, language: getLang() }), preview: false }; }
      catch (e) { if (isUnavailable(e) && text) return { data: { text }, preview: false }; throw e; }
    },

    /* ---------- Today and the Day Book ---------- */
    today() {
      return resolve("/api/today", async () => {
        const customers = S.customers();
        const stock = S.stockAll();
        return {
          pos: { state: "ok", message: null },
          sales: { total: 248600, count: 31, credit: 96200 },
          receivable: { total: customers.reduce((a, c) => a + c.owed, 0), over60: customers.reduce((a, c) => a + c.due_over_60, 0) },
          lowStock: { count: stock.filter((p) => p.quantity <= p.low_stock_level).length, items: [] },
          expiring: { count: 4, items: [] },
          customers, approvals: { items: S.approvals() }, setup: { steps: S.setupSteps(true) },
        };
      });
    },
    daybook(date) {
      return resolve(`/api/daybook${date ? `?date=${encodeURIComponent(date)}` : ""}`, async () => S.daybook(date));
    },

    /* ---------- Customers ---------- */
    customers() { return resolve("/api/customers", async () => ({ list: S.customers(), partial: false, pos: { state: "ok" } })); },
    customerLedger(id) { return resolve(`/api/customers/${encodeURIComponent(id)}`, async () => ({ ledger: S.customerLedger(id), partial: false, pos: { state: "ok" } })); },
    setCreditLimit(id, limit, pin) { return mutate(`/api/customers/${encodeURIComponent(id)}/credit-limit`, { limit, pin }); },
    reminders() { return resolve("/api/reminders", async () => ({ items: S.reminders() })); },
    sendReminder(customer, message, sendAt) { return mutate("/api/reminders", { customer_id: customer.id, message, send_at: sendAt }); },

    /* ---------- Money ---------- */
    entries(kind) { return resolve(`/api/entries?kind=${kind}`, async () => ({ items: S.entries(kind) })); },
    approvals() { return resolve("/api/approvals", async () => ({ items: S.approvals() })); },
    decide(id, decision) { return mutate(`/api/approvals/${id}`, { decision }); },

    /* ---------- Stock ---------- */
    stock() {
      return resolve("/api/stock", async () => {
        const items = S.stockAll();
        return {
          items,
          low: { rows: items.filter((p) => p.quantity <= p.low_stock_level).map((p) => ({ product_name: p.name, unit_name: p.unit, quantity: p.quantity, low_stock_level: p.low_stock_level })) },
          expiring: { rows: items.slice(0, 4).map((p) => ({ product_name: p.name, expiry_date: p.next_expiry, days_to_expiry: Math.round((new Date(p.next_expiry) - Date.now()) / 86400000), quantity_left: p.batches[0].left })) },
        };
      });
    },
    adjustStock(productId, change, reason) { return mutate("/api/stock/adjust", { product_id: productId, change, reason }); },

    /* ---------- Reports ---------- */
    reports(period) {
      return resolve(`/api/reports?period=${period}`, async () => ({
        sales: { current: 3184000, previous: period === "last" ? null : 3620000, sameDaysPrevious: period === "last" ? null : 2710000, daysSoFar: period === "last" ? null : new Date().getDate(), count: 402, credit: 912000 },
        topProducts: [{ name: "Panadol 500mg", value: 482000, quantity: 402 }, { name: "Augmentin 625", value: 391000, quantity: 75 }, { name: "Surgical gloves", value: 244000, quantity: 271 }, { name: "ORS sachets", value: 168000, quantity: 20 }, { name: "Brufen 400", value: 151000, quantity: 28 }],
        daily: S.salesByDay(), slow: S.slowMovers(), insights: S.insights(),
      }));
    },

    /* ---------- Add data ---------- */
    importPreview(file) { return mutateUpload("/api/import/preview", file, () => S.importPreview(file.name)); },
    importCommit() { return mutate("/api/import/commit", {}); },
    scanBill(file) { return mutateUpload("/api/scan", file, () => S.scanDraft(), { maxBytes: 4 * 1024 * 1024 }); },
    /** Save the lines the owner kept from a scanned page (all of them when keep is omitted). */
    confirmScan(draftId, keep) { return mutate(`/api/entries/${draftId}/confirm`, keep ? { keep } : {}); },
    posDiscoveryPermission() {
      return resolve("/api/pos-discovery/permission", async () => ({ allowed: false, scope: "schema_only", granted_at: null, granted_by: null, revoked_at: null, revoked_by: null }));
    },
    setPosDiscoveryPermission(allow) {
      return mutate("/api/pos-discovery/permission", { allow }, () => ({ ok: true, allowed: Boolean(allow), scope: "schema_only" }));
    },

    /* ---------- Settings ---------- */
    settings() { return resolve("/api/settings", async () => ({ ...S.settings(), ...localSettings() })); },
    saveSettings(patch) {
      return mutate("/api/settings", patch, () => {
        try { localStorage.setItem("munshi.preview.settings", JSON.stringify({ ...localSettings(), ...patch })); } catch { /* ignore */ }
        return patch;
      });
    },
    team() { return resolve("/api/team", async () => ({ items: S.team() })); },
    invite(phone, role) { return mutate("/api/team/invite", { phone, role }); },
    setPin(pin, currentPin) { return mutate("/api/pin", { pin, ...(currentPin ? { current_pin: currentPin } : {}) }); },
    activity() { return resolve("/api/activity", async () => ({ items: S.activity() })); },
    plan() { return resolve("/api/plan", async () => S.plan()); },
    connections() { return resolve("/api/connections", async () => S.connections()); },
    async exportData() {
      const r = await mutate("/api/data/export", {});
      if (!r.preview) downloadText("munshi-export.json", JSON.stringify(r.data, null, 2), "application/json");
      return r;
    },
    deleteData(pin) { return mutate("/api/data/delete", { pin }); },
  };
}

/** One consistent way to tell the user whether a change really happened. */
export function resultToast(result, doneMessage) {
  if (result.preview) toast(t("Demo: nothing was saved."));
  else toast(doneMessage);
}
