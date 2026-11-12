// Staff console data layer. Live where the API exists (tenants, agents, usage, audit, and the write actions);
// sample data, always tagged "Preview", for messaging, AI quality and billing until those endpoints are built.
//
// CONTRACT for the unbuilt parts (JSON, staff only):
//   GET /api/admin/overview   -> { questionsToday, failedToday, p95Seconds, confirmRejectRate, series: [..7 days] }
//   GET /api/admin/messaging  -> { window: { delivered, read, failed }, templates: [{ name, language, status, sent }], failures: [{ when, shop, reason }] }
//   GET /api/admin/quality    -> { versions: { planner, catalogue, prompt, asr }, metrics: [{ label, value, target, ok }] }
//   GET /api/admin/billing    -> { plans: [{ name, price }], costPerTenant: [{ name, cost, price }] }
//   POST /api/admin/agents/rollout { version, url, sha256 }
import { isUnavailable } from "/common/api.js";
import * as S from "/common/samples.js";

export function createAdminData(api) {
  const gone = new Set();

  async function resolve(path, sample) {
    if (!gone.has(path)) {
      try { return { data: await api.get(path), preview: false }; }
      catch (e) { if (!isUnavailable(e)) throw e; gone.add(path); }
    }
    return { data: await sample(), preview: true };
  }

  return {
    tenants: () => api.get("/api/admin/tenants"),
    agents: () => api.get("/api/admin/agents"),
    usage: () => api.get("/api/admin/usage"),
    audit: () => api.get("/api/admin/audit"),
    overviewExtras: () => resolve("/api/admin/overview", async () => S.adminOverviewExtras()),
    messaging: () => resolve("/api/admin/messaging", async () => S.messaging()),
    quality: () => resolve("/api/admin/quality", async () => S.quality()),
    billing: () => resolve("/api/admin/billing", async () => S.billing()),

    createTenant: (body) => api.post("/api/admin/tenants", body),
    setTenantStatus: (id, status) => api.post(`/api/admin/tenants/${id}/status`, { status }),
    createShop: (tenantId, name) => api.post(`/api/admin/tenants/${tenantId}/shops`, { name }),
    createUser: (tenantId, body) => api.post(`/api/admin/tenants/${tenantId}/users`, body),
    setUserActive: (id, active) => api.post(`/api/admin/users/${id}/active`, { active }),
    enrollmentCode: (shopId) => api.post(`/api/admin/shops/${shopId}/enrollment-code`, {}),
    rotateAgent: (id) => api.post(`/api/admin/agents/${id}/rotate`, {}),
    revokeAgent: (id) => api.post(`/api/admin/agents/${id}/revoke`, {}),
    async rollout(body) {
      try { return { preview: false, data: await api.post("/api/admin/agents/rollout", body) }; }
      catch (e) { if (!isUnavailable(e)) throw e; return { preview: true, data: {} }; }
    },
  };
}
