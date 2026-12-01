import { api, buildQuery } from "./client";

/**
 * Endpoint catalogue — one function per backend operation.
 * Pages depend on these instead of hard-coded URLs, which keeps route
 * changes in one place and makes the API surface greppable.
 */
export const endpoints = {
  // ---- auth -------------------------------------------------------------
  me: () => api.get("/api/auth/me"),

  // ---- settings / dashboard / search ------------------------------------
  getSettings: () => api.get("/api/settings"),
  updateSettings: (payload) => api.put("/api/settings", payload),
  dashboard: () => api.get("/api/dashboard"),
  ledgerPages: () => api.get("/api/ledger/pages"),
  addLedgerPage: (file) => { const form = new FormData(); form.append("file", file); return api.post("/api/ledger/pages", form); },
  ledgerPage: (id) => api.get(`/api/ledger/pages/${id}`),
  saveLedgerPage: (id, rows) => api.put(`/api/ledger/pages/${id}`, { rows }),
  webDashboard: () => api.get("/api/web-dashboard"),
  webDashboardOn: () => api.post("/api/web-dashboard", {}),
  webDashboardOff: () => api.delete("/api/web-dashboard"),
  readLedgerOnline: (id) => api.post(`/api/ledger/pages/${id}/read-online`, {}),
  importLedgerPage: (id, body) => api.post(`/api/ledger/pages/${id}/import`, body),
  whatsappStatus: () => api.get("/api/whatsapp/status"),
  whatsappSetup: () => api.get("/api/whatsapp/setup"),
  saveWhatsapp: (body) => api.post("/api/whatsapp/setup", body),
  whatsappPreview: (kind, ref) => api.get(`/api/whatsapp/preview?kind=${kind}&ref=${ref}`),
  whatsappSend: (body) => api.post("/api/whatsapp/send", body),
  whatsappMessages: () => api.get("/api/whatsapp/messages"),
  retryWhatsapp: (id, anyway) => api.post(`/api/whatsapp/messages/${id}/retry`, { anyway }),
  restock: () => api.get("/api/analytics/restock"),
  forecast: () => api.get("/api/analytics/forecast"),
  forecastHistory: (id) => api.get(`/api/analytics/forecast/${id}`),
  margins: (params) => api.get(`/api/analytics/margins${buildQuery(params)}`),
  analyticsSettings: () => api.get("/api/analytics/settings"),
  saveAnalyticsSettings: (body) => api.post("/api/analytics/settings", body),
  dashboardOnline: () => api.get("/api/dashboard/online"),
  search: (q, options) => api.get(`/api/search${buildQuery({ q })}`, options),

  // ---- catalogue --------------------------------------------------------
  listCategories: (params, options) =>
    api.get(`/api/categories${buildQuery(params)}`, options),
  listUnits: (params, options) => api.get(`/api/units${buildQuery(params)}`, options),

  // ---- people / products (generic entity CRUD) --------------------------
  listEntity: (name, params, options) =>
    api.get(`/api/${name}${buildQuery(params)}`, options),
  getEntity: (name, id, options) => api.get(`/api/${name}/${id}`, options),
  lookupProduct: (code, options) =>
    api.get(`/api/products/lookup/${encodeURIComponent(code)}`, options),
  createEntity: (name, payload) => api.post(`/api/${name}`, payload),
  updateEntity: (name, id, payload) => api.put(`/api/${name}/${id}`, payload),
  archiveEntity: (name, id) => api.post(`/api/${name}/${id}/archive`),

  // ---- custom fields on core tables --------------------------------------
  listCoreFields: (coreTable) => api.get(`/api/cfields/${coreTable}`),

  // ---- sales -------------------------------------------------------------
  createSale: (payload) => api.post("/api/sales", payload),
  listSales: (params, options) => api.get(`/api/sales${buildQuery(params)}`, options),
  getSale: (id, options) => api.get(`/api/sales/${id}`, options),
  voidSale: (id) => api.post(`/api/sales/${id}/void`),
  saleFields: (options) => api.get("/api/sales/cfields", options),

  // ---- inventory ---------------------------------------------------------
  adjustStock: (payload) => api.post("/api/stock/adjust", payload),
  listMovements: (params, options) =>
    api.get(`/api/stock/movements${buildQuery(params)}`, options),
  listPurchases: (params, options) =>
    api.get(`/api/purchases${buildQuery(params)}`, options),
  createPurchase: (payload) => api.post("/api/purchases", payload),

  // ---- expenses ----------------------------------------------------------
  listExpenses: (params, options) =>
    api.get(`/api/expenses${buildQuery(params)}`, options),
  createExpense: (payload) => api.post("/api/expenses", payload),
  reverseExpense: (id, replacement) => api.post(`/api/expenses/${id}/reverse`, { replacement }),

  // ---- users -------------------------------------------------------------
  listUsers: () => api.get("/api/users"),
  createUser: (payload) => api.post("/api/users", payload),
  updateUser: (id, payload) => api.put(`/api/users/${id}`, payload),

  // ---- businesses (multi-tenant) --------------------------------------------
  listBusinesses: () => api.get("/api/businesses"),
  createBusiness: (payload) => api.post("/api/businesses", payload),
  renameBusiness: (id, name) => api.put(`/api/businesses/${id}`, { name }),

  // ---- backups / audit / recycle ------------------------------------------
  listBackups: (options) => api.get("/api/backups", options),
  createBackup: () => api.post("/api/backups"),
  restoreBackup: (filename) => api.post(`/api/backups/${encodeURIComponent(filename)}/restore`),
  listAudit: (params) => api.get(`/api/audit${buildQuery(params)}`),
  listRecycle: () => api.get("/api/recycle"),
  // Bin items carry only `table` + `id`: builder lists (cx_*) restore through /records.
  restoreRecycleItem: ({ table, id }) =>
    api.post(`/api/${table.startsWith("cx_") ? "records/" : ""}${encodeURIComponent(table)}/${id}/restore`),

  // ---- business builder ----------------------------------------------------
  proposeLists: (body) => api.post("/api/builder/propose", body),
  applyLists: (body) => api.post("/api/builder/apply", body),
  listTables: () => api.get("/api/builder/tables"),
  getTable: (tableId) => api.get(`/api/builder/tables/${tableId}`),
  getTableByName: (tname) => api.get(`/api/builder/tables/${encodeURIComponent(tname)}`),
  createTable: (payload) => api.post("/api/builder/tables", payload),
  updateTable: (tableId, payload) => api.patch(`/api/builder/tables/${tableId}`, payload),
  archiveTable: (tableId) => api.post(`/api/builder/tables/${tableId}/archive`),
  addTableField: (tableId, payload) => api.post(`/api/builder/tables/${tableId}/fields`, payload),
  renameField: (fieldId, name) => api.patch(`/api/builder/fields/${fieldId}`, { name }),
  archiveField: (fieldId) => api.post(`/api/builder/fields/${fieldId}/archive`),

  // ---- uploads (image / file fields) ---------------------------------------
  uploadFile: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post("/api/uploads", fd);
  },

  // ---- reports ---------------------------------------------------------------
  reportSummary: (params) => api.get(`/api/reports/summary${buildQuery(params)}`),
  reportSales: (params) => api.get(`/api/reports/sales${buildQuery(params)}`),
  reportByProduct: (params) => api.get(`/api/reports/sales/by-product${buildQuery(params)}`),
  reportExpenses: (params) => api.get(`/api/reports/expenses${buildQuery(params)}`),
  reportStock: () => api.get("/api/reports/stock"),
  reportCustom: (tname, params) =>
    api.get(`/api/reports/custom/${encodeURIComponent(tname)}${buildQuery(params)}`),

  // ---- records on builder tables --------------------------------------------
  listRecords: (tname, params) =>
    api.get(`/api/records/${encodeURIComponent(tname)}${buildQuery(params)}`),
  getRecord: (tname, id) =>
    api.get(`/api/records/${encodeURIComponent(tname)}/${id}`),
  createRecord: (tname, payload) =>
    api.post(`/api/records/${encodeURIComponent(tname)}`, payload),
  updateRecord: (tname, id, payload) =>
    api.put(`/api/records/${encodeURIComponent(tname)}/${id}`, payload),
  archiveRecord: (tname, id) =>
    api.post(`/api/records/${encodeURIComponent(tname)}/${id}/archive`),
  exportCsvUrl: (tname) => `/api/records/${encodeURIComponent(tname)}/export`,
  restoreTable: (tableId) => api.post(`/api/builder/tables/${tableId}/restore`),
  exportXlsxUrl: (tname) =>
    `/api/records/${encodeURIComponent(tname)}/export?format=xlsx`,
  // The API reads `preview` from the query string; anywhere else it imports for real.
  importRecords: (tname, formData, { preview } = {}) =>
    api.post(`/api/records/${encodeURIComponent(tname)}/import${preview ? "?preview=1" : ""}`, formData),
  recordHistory: (tname, id) =>
    api.get(`/api/records/${encodeURIComponent(tname)}/${id}/history`),

  // ---- templates (industry starter structures) -------------------------------
  listTemplates: () => api.get("/api/templates"),
  applyTemplate: (key) => api.post(`/api/templates/${encodeURIComponent(key)}/apply`),

  // ---- returns & partial payments ---------------------------------------------
  returnSale: (id, payload) => api.post(`/api/sales/${id}/return`, payload),
  addSalePayment: (id, payload) => api.post(`/api/sales/${id}/payments`, payload),
  reportOutstanding: () => api.get("/api/reports/outstanding"),

  // ---- public forms -------------------------------------------------------------
  publicFormConfig: (tname) => api.get(`/api/public/${encodeURIComponent(tname)}/form`),
  submitPublicForm: (tname, payload) =>
    api.post(`/api/public/${encodeURIComponent(tname)}`, payload),

  // ---- external POS connections (read-only) --------------------------------------
  listExtConnections: () => api.get("/api/ext/connections"),
  createExtConnection: (payload) => api.post("/api/ext/connections", payload),
  testExtConnection: (id) => api.post(`/api/ext/connections/${id}/test`),
  discoverExtConnection: (id) => api.post(`/api/ext/connections/${id}/discover`),
  listExtTables: (id) => api.get(`/api/ext/connections/${id}/tables`),
  approveExtTable: (id, table, revoke = false) =>
    api.post(`/api/ext/connections/${id}/tables/${encodeURIComponent(table)}/approve`,
      { revoke }),
  browseExtRows: (id, table, params) =>
    api.get(`/api/ext/connections/${id}/tables/${encodeURIComponent(table)}/rows${buildQuery(params)}`),

  // ---- AI assistant ------------------------------------------------------------
  aiStatus: () => api.get("/api/ai/status"),
  customerLedger: (id) => api.get(`/api/customers/${id}/ledger`),
  receivePayment: (id, payload) => api.post(`/api/customers/${id}/payments`, payload),
  phones: () => api.get("/api/phones"),
  openPairing: (userId) => api.post("/api/phones/pairing", { user_id: userId }),
  watchPairing: (id) => api.get(`/api/phones/pairing/${id}`),
  closePairing: (id) => api.delete(`/api/phones/pairing/${id}`),
  revokePhone: (id) => api.post(`/api/phones/${id}/revoke`),
  aiRequestAccess: () => api.post("/api/ai/access/request"),
  paymentMethods: () => api.get("/api/payment-methods"),
  setPaymentMethods: (enabled) => api.post("/api/payment-methods", { enabled }),
  heldSales: () => api.get("/api/held-sales"),
  holdSale: (body) => api.post("/api/held-sales", body),
  takeHeldSale: (id) => api.delete(`/api/held-sales/${id}`),
  supplierLedger: (id) => api.get(`/api/suppliers/${id}/ledger`),
  paySupplier: (id, body) => api.post(`/api/suppliers/${id}/payments`, body),
  getPurchase: (id) => api.get(`/api/purchases/${id}`),
  returnPurchase: (id, body) => api.post(`/api/purchases/${id}/return`, body),
  orders: () => api.get("/api/purchase-orders"),
  createOrder: (body) => api.post("/api/purchase-orders", body),
  updateOrder: (id, body) => api.put(`/api/purchase-orders/${id}`, body),
  cancelOrder: (id) => api.post(`/api/purchase-orders/${id}/cancel`),
  receiveOrder: (id, body) => api.post(`/api/purchase-orders/${id}/receive`, body),
  income: (params) => api.get(`/api/income${buildQuery(params)}`),
  addIncome: (body) => api.post("/api/income", body),
  reverseIncome: (id) => api.post(`/api/income/${id}/reverse`),
  shifts: () => api.get("/api/shifts"),
  openShift: (body) => api.post("/api/shifts/open", body),
  moveCash: (id, body) => api.post(`/api/shifts/${id}/cash`, body),
  closeShift: (id, body) => api.post(`/api/shifts/${id}/close`, body),
  cashflow: (params) => api.get(`/api/reports/cashflow${buildQuery(params)}`),
  aiVoice: () => api.get("/api/ai/voice"),
  aiSetVoice: (choice) => api.post("/api/ai/voice", choice),
  aiInstallVoice: () => api.post("/api/ai/voice/install"),
  aiTeam: () => api.get("/api/ai/team"),
  aiSetTeam: (userId, allow) => api.post("/api/ai/team", { user_id: userId, allow }),
  aiBusiness: () => api.get("/api/ai/business"),
  aiInvite: () => api.post("/api/ai/business/invite"),
  aiJoin: (code) => api.post("/api/ai/business/join", { code }),
  aiAllowShop: (shopId, allowed) => api.post(`/api/ai/business/shops/${shopId}`, { allowed }),
  aiConfirm: (actionId, accept) => api.post("/api/ai/confirm", { action_id: actionId, accept, screen: true }),
  aiAsk: (question, page) => api.post("/api/ai/ask", { question, screen: true, page }),
  aiOperated: (ok) => api.post("/api/ai/operated", { ok }),
  aiChat: (before) => api.get(`/api/ai/chat${buildQuery({ before, limit: 40 })}`),
  aiChatNote: (role, text, done) => api.post("/api/ai/chat/note", { role, text, done }),
  aiMemory: () => api.get("/api/ai/memory"),
  aiSetMemory: (engine) => api.post("/api/ai/memory", { engine }),
  aiInstallMemory: () => api.post("/api/ai/memory/install"),
  aiSetKey: (key) => api.post("/api/ai/key", { key }),
  aiTranscribe: (formData) => api.post("/api/ai/transcribe", formData),
  aiTts: (text) => api.post("/api/ai/tts", { text }, { raw: true }),
  aiAnalytics: () => api.get("/api/ai/analytics"),

  // ---- super admin (platform-level, cross-tenant) ------------------------
  superOverview: () => api.get("/api/super/overview"),
  superCreateBusiness: (payload) => api.post("/api/super/businesses", payload),
  superSetBusinessActive: (id, active) =>
    api.put(`/api/super/businesses/${id}/active`, { active }),
  superBusinessDetail: (id) => api.get(`/api/super/businesses/${id}`),
  superAiLog: (businessId) =>
    api.get(`/api/super/ai-log?business_id=${businessId}&limit=100`),
  superAiLogAll: (limit = 300) =>
    api.get(`/api/super/ai-log?limit=${limit}`),

  // ---- AI agents (standalone agent product, AI-only accounts) -------------
  agentList: () => api.get("/api/super/agents"),
  agentDetail: (id) => api.get(`/api/super/agents/${id}`),
  agentSetActive: (id, active) =>
    api.put(`/api/super/agents/${id}/active`, { active }),
  agentSignup: (payload) => api.post("/api/agent/signup", payload),

  // ---- setup: demo data & business package ----------------------------------------
  setupStatus: () => api.get("/api/setup/status"),
  loadDemoData: () => api.post("/api/setup/demo-data"),
  setupProgress: () => api.get("/api/setup/progress"),
  completeSetupStep: (step) => api.post("/api/setup/progress", { step }),
  screenHelp: (path) => api.get(`/api/setup/help?path=${encodeURIComponent(path)}`),
  restorePackage: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post("/api/setup/package/restore", fd);
  },
  firstImport: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post("/api/setup/package/first-import", fd);
  },
  packageUrl: "/api/setup/package",

  // ---- builder field settings (per-field permissions / workflows) ------------------
  updateFieldSettings: (fieldId, patch) =>
    api.patch(`/api/builder/fields/${fieldId}`, patch),
  restoreField: (fieldId) => api.post(`/api/builder/fields/${fieldId}/restore`),
};
