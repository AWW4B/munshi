// The data layer for the shop app. Views never call endpoints directly; they call this.
// Real screens show only the shop's own data. When something cannot be read, the error reaches the screen, which shows an honest
// state (shop computer offline, not set up, not allowed) with the next step. Nothing is ever filled in with samples.
//
// Endpoints, all JSON, all authenticated, all scoped to the signed-in tenant:
//   GET  /api/status                     -> { shopComputer: { online }, approvals, phonesWaiting, checkedAt }
//   GET  /api/today                      -> { pos, sales, receivable, lowStock, expiring, customers, approvals, setup }
//   GET  /api/daybook?date=              -> { date, in, out, totals, partial, pos }
//   GET  /api/customers                  -> { list, partial, pos }      GET /api/customers/{id} -> { ledger, partial, pos }
//   POST /api/customers/{id}/credit-limit  { limit, pin }
//   GET  /api/reminders  POST /api/reminders
//   GET  /api/entries?kind=sales|purchases|payments|expenses -> { items }
//   POST /api/entries/draft { text } | { fields }   POST /api/entries/{id}/confirm | /undo
//   GET  /api/approvals  POST /api/approvals/{id} { decision }
//   GET  /api/stock  POST /api/stock/adjust
//   GET  /api/reports?period=this|last   -> { sales: { current, previous, sameDaysPrevious, daysSoFar, count, credit }, topProducts, daily, slow, insights }
//   POST /api/explain
//   GET|POST /api/settings  POST /api/pin  GET /api/team  POST /api/team/invite  POST /api/team/join (public)
//   GET /api/activity  GET /api/plan  GET /api/connections  POST /api/data/export  POST /api/data/delete
//   POST /api/import/preview  POST /api/import/commit  POST /api/scan
//   GET /api/ai-access  POST /api/ai-access/request { note }
import { isUnavailable } from "/common/api.js";
import { getLang } from "/common/i18n.js";
import { toast, downloadText } from "/common/lib.js";
import { t } from "/common/i18n.js";

export const CONFIG = { allowSample: false };

// Questions older versions of the app asked on the owner's behalf. They are hidden from "recent questions".
const SYSTEM_QUESTIONS = new Set(["Sales today", "Total receivables", "Low stock", "Expiring soon", "Udhaar ageing", "Top products", "Sales this month", "Sales last month"]);
const ENTRY_WORDS = /(udhaar|udhar|diye|diya|liye|khareed|kharid|becha|bech|mila|received|paid|payment|carton|dozen|kharcha|expense|sold|bought)/i;

export function createData(api) {
  let threadId = null;
  let pendingConfirm = null;

  async function resolve(path) {
    return { data: await api.get(path), preview: false };
  }

  async function mutate(path, body) {
    return { ok: true, preview: false, data: await api.post(path, body) };
  }

  async function mutateUpload(path, file, options) {
    return { ok: true, preview: false, data: await api.upload(path, file, options) };
  }

  const resetConversation = () => { threadId = null; pendingConfirm = null; };
  const clearCache = () => resetConversation();

  return {
    sampleOn: () => false,
    demoAllowed: () => false,
    setSample() {},
    clearCache,
    resolve, mutate,

    /* ---------- Status ---------- */
    status() {
      return resolve("/api/status");
    },

    /* ---------- Asking ---------- */
    async ask(question, shopId, opts = {}) {
      const body = { question, ...(shopId ? { shop_id: shopId } : {}), ...(threadId ? { thread_id: threadId } : {}), ...(opts.sttConfidence ? { stt_confidence: opts.sttConfidence } : {}) };
      if (pendingConfirm && question) { body.confirm_token = pendingConfirm; body.confirm = false; }
      pendingConfirm = null;
      return this._ask(await api.post("/api/ask", body), question);
    },
    async confirmAsk(token, shopId) {
      pendingConfirm = null;
      return this._ask(await api.post("/api/ask", { question: "", confirm_token: token, confirm: true, ...(threadId ? { thread_id: threadId } : {}), ...(shopId ? { shop_id: shopId } : {}) }), "");
    },
    async askVoice(blob) {
      const res = await api.upload("/api/ask/voice", new File([blob], "speech", { type: blob.type }), { field: "audio", maxBytes: 10 * 1024 * 1024 });
      return this._ask(res, "");
    },
    async _ask(res, question) {
      if (res.thread_id) threadId = res.thread_id;
      if (res.kind === "confirm") pendingConfirm = res.confirm_token;
      if (!res.request_id && res.kind === "message" && question && ENTRY_WORDS.test(question) && /\d/.test(question)) {
        const draft = await this.draftEntry(question);
        return { kind: "draft", draft: draft.data, preview: draft.preview, answer: draft.data.spoken };
      }
      return { ...res, preview: false };
    },
    feedback(requestId, kind, detail) { return api.post("/api/feedback", { request_id: requestId, kind, detail }); },
    /* ---------- Chats: kept on the server, listed, reopened and deleted by their owner ---------- */
    chats: () => api.get("/api/conversations"),
    chat: (id) => api.get(`/api/conversations/${id}`),
    deleteChat: (id) => api.delete(`/api/conversations/${id}`),
    deleteMessage: (chatId, messageId) => api.delete(`/api/conversations/${chatId}/messages/${messageId}`),
    currentChat: () => threadId,
    openChat(id) { threadId = id; pendingConfirm = null; },
    newChat: () => resetConversation(),
    async history() {
      const items = await api.get("/api/history");
      return items.filter((i) => !SYSTEM_QUESTIONS.has(i.question));
    },
    draftEntry(input) {
      const spoken = typeof input === "string";
      return mutate("/api/entries/draft", spoken ? { text: input } : { fields: input });
    },
    confirmDraft(id) { return mutate(`/api/entries/${id}/confirm`, {}); },
    undoEntry(id) { return mutate(`/api/entries/${id}/undo`, {}); },
    async explain(topic, text) {
      try { return { data: await api.post("/api/explain", { topic, text, language: getLang() }), preview: false }; }
      catch (e) { if (isUnavailable(e) && text) return { data: { text }, preview: false }; throw e; }
    },

    /* ---------- Today and the Day Book ---------- */
    today() { return resolve("/api/today"); },
    daybook(date) { return resolve(`/api/daybook${date ? `?date=${encodeURIComponent(date)}` : ""}`); },

    /* ---------- Customers ---------- */
    customers() { return resolve("/api/customers"); },
    customerLedger(id) { return resolve(`/api/customers/${encodeURIComponent(id)}`); },
    setCreditLimit(id, limit, pin) { return mutate(`/api/customers/${encodeURIComponent(id)}/credit-limit`, { limit, pin }); },
    reminders() { return resolve("/api/reminders"); },
    sendReminder(customer, message, sendAt) { return mutate("/api/reminders", { customer_id: customer.id, message, send_at: sendAt }); },

    /* ---------- Money ---------- */
    entries(kind) { return resolve(`/api/entries?kind=${kind}`); },
    approvals() { return resolve("/api/approvals"); },
    decide(id, decision) { return mutate(`/api/approvals/${id}`, { decision }); },

    /* ---------- Stock ---------- */
    stock() { return resolve("/api/stock"); },
    adjustStock(productId, change, reason) { return mutate("/api/stock/adjust", { product_id: productId, change, reason }); },

    /* ---------- Reports ---------- */
    reports(period) { return resolve(`/api/reports?period=${period}`); },

    /* ---------- Add data ---------- */
    importPreview(file) { return mutateUpload("/api/import/preview", file, {}); },
    importCommit() { return mutate("/api/import/commit", {}); },
    scanBill(file) { return mutateUpload("/api/scan", file, { maxBytes: 4 * 1024 * 1024 }); },
    confirmScan(draftId, keep) { return mutate(`/api/entries/${draftId}/confirm`, keep ? { keep } : {}); },

    /* ---------- POS Agent Settings (in-process agent) ---------- */
    serverCheck: () => api.get("/api/server/check"),
    posStatus: () => api.get("/api/pos/status"),
    posCandidates: () => api.get("/api/pos/candidates"),
    posSource: (kind, path) => api.post("/api/pos/source", { kind, path }),
    posMapping: () => api.get("/api/pos/mapping"),
    confirmPosMapping: (edits) => api.post("/api/pos/mapping", { edits }),
    posTables: (tables) => api.post("/api/pos/tables", { tables }),
    posGlossary: (text) => api.post("/api/pos/glossary", { text }),
    posFeedback: (question, sql) => api.post("/api/pos/feedback", { question, sql }),
    posLinkStatus: () => api.get("/api/pos/link"),
    posLink: (code, cloud_url) => api.post("/api/pos/link", { code, ...(cloud_url ? { cloud_url } : {}) }),
    posUnlink: () => api.delete("/api/pos/link"),
    createLoginLink: () => api.post("/api/auth/link/start", {}),
    createAgentCode: (shopId) => api.post("/api/shop/agent-code", shopId ? { shop_id: shopId } : {}),

    /* ---------- AI access: the assistant is switched on per shop by Munshi (see /common/access.js) ---------- */
    aiAccess: () => api.get("/api/ai-access"),                                                                // { status: none|pending|approved|denied, note, requested_at, decided_at, decision_note, linked }
    requestAiAccess: (note) => api.post("/api/ai-access/request", note ? { note } : {}),

    /* ---------- Settings ---------- */
    settings() { return resolve("/api/settings"); },
    saveSettings(patch) { return mutate("/api/settings", patch); },
    team() { return resolve("/api/team"); },
    invite: (role, phone) => mutate("/api/team/invite", { role, phone }),
    setPin(pin, currentPin) { return mutate("/api/pin", { pin, ...(currentPin ? { current_pin: currentPin } : {}) }); },
    activity() { return resolve("/api/activity"); },
    plan() { return resolve("/api/plan"); },
    connections() { return resolve("/api/connections"); },
    async exportData() {
      const r = await mutate("/api/data/export", {});
      if (!r.preview) downloadText("munshi-export.json", JSON.stringify(r.data, null, 2), "application/json");
      return r;
    },
    deleteData(pin) { return mutate("/api/data/delete", { pin }); },
  };
}

export function resultToast(result, doneMessage) {
  if (result.preview) toast(t("Demo: nothing was saved."));
  else toast(doneMessage);
}
