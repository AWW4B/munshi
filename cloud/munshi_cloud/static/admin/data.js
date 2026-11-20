// Staff console data layer. All live API endpoints; no sample data.
export function createAdminData(api) {
  return {
    tenants: () => api.get("/api/admin/tenants"),
    agents: () => api.get("/api/admin/agents"),
    usage: () => api.get("/api/admin/usage"),
    audit: () => api.get("/api/admin/audit"),
    requests: (status = "problems") => api.get(`/api/admin/requests?status=${status}`),
    overviewExtras: async () => ({ data: await api.get("/api/admin/overview"), preview: false }),
    messaging: async () => ({ data: await api.get("/api/admin/messaging"), preview: false }),
    quality: async () => ({ data: await api.get("/api/admin/quality"), preview: false }),
    billing: async () => ({ data: await api.get("/api/admin/billing"), preview: false }),

    createTenant: (body) => api.post("/api/admin/tenants", body),
    setTenantStatus: (id, status) => api.post(`/api/admin/tenants/${id}/status`, { status }),
    createShop: (tenantId, name) => api.post(`/api/admin/tenants/${tenantId}/shops`, { name }),
    createUser: (tenantId, body) => api.post(`/api/admin/tenants/${tenantId}/users`, body),
    setUserActive: (id, active) => api.post(`/api/admin/users/${id}/active`, { active }),
    enrollmentCode: (shopId) => api.post(`/api/admin/shops/${shopId}/enrollment-code`, {}),
    revokeAgent: (id) => api.post(`/api/admin/agents/${id}/revoke`, {}),

    // Staff management (Admin only)
    staff: () => api.get("/api/admin/staff"),
    createStaff: (body) => api.post("/api/admin/staff", body),
    setStaffActive: (id, active) => api.post(`/api/admin/staff/${id}/active`, { active }),
  };
}
