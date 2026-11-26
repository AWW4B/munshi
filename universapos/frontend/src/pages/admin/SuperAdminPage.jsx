import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { Spinner } from "../../components/ui/Feedback";
import { useResource } from "../../hooks/useResource";
import { setActingBusiness } from "../../api/client";

const fmtMoney = (n) =>
  Number(n || 0).toLocaleString(undefined, { maximumFractionDigits: 2 });

/**
 * Platform Console — tenant management for the platform super admin.
 * Shows every registered shop with its size, sales and AI usage/cost,
 * lets the platform admin onboard a new tenant (shop + Owner user) and
 * activate/deactivate tenants. Deactivating blocks logins instantly.
 */
export default function SuperAdminPage() {
  const { isSuper } = useAuth();
  const toast = useToast();
  const { data, loading, refetch } = useResource(() => endpoints.superOverview(), []);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({
    name: "", owner_username: "", owner_display_name: "", owner_password: "",
  });
  const [toggling, setToggling] = useState(null);

  // Platform-wide AI assistant switch (settings key `ai_enabled`, super-only).
  const aiSettings = useResource(() => endpoints.getSettings(), []);
  const aiEnabled = String(aiSettings.data?.ai_enabled ?? "0") === "1";
  const [aiBusy, setAiBusy] = useState(false);

  async function toggleAi() {
    setAiBusy(true);
    try {
      const next = aiEnabled ? "0" : "1";
      await endpoints.updateSettings({ ai_enabled: next });
      toast.show(next === "1"
        ? "AI assistant enabled for all shops."
        : "AI assistant disabled for all shops.");
      aiSettings.refetch();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setAiBusy(false);
    }
  }

  // Tenant drill-down: owner, users, DB schema, AI question log
  const [detail, setDetail] = useState(null);       // {detail, aiLog}
  const [detailId, setDetailId] = useState(null);

  async function openDetail(biz) {
    setDetailId(biz.id);
    setDetail(null);
    try {
      const [d, log] = await Promise.all([
        endpoints.superBusinessDetail(biz.id),
        endpoints.superAiLog(biz.id).catch(() => ({ items: [], total: 0 })),
      ]);
      setDetail({ ...d, aiLog: log.items ?? [] });
    } catch (err) {
      toast.error(err.message);
      setDetailId(null);
    }
  }

  if (!isSuper) {
    return <div className="empty-state">Only the platform super admin can open this page.</div>;
  }

  const set = (key) => (event) =>
    setForm((f) => ({ ...f, [key]: event.target.value }));

  async function createShop(event) {
    event.preventDefault();
    setCreating(true);
    try {
      await endpoints.superCreateBusiness(form);
      toast.show(`Shop "${form.name}" created.`);
      setForm({ name: "", owner_username: "", owner_display_name: "", owner_password: "" });
      refetch();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setCreating(false);
    }
  }

  async function toggleActive(biz) {
    setToggling(biz.id);
    try {
      await endpoints.superSetBusinessActive(biz.id, !biz.is_active);
      toast.show(biz.is_active ? `${biz.name} deactivated.` : `${biz.name} activated.`);
      refetch();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setToggling(null);
    }
  }

  return (
    <>
      <div className="console-head">
        <div>
          <h2 className="console-title">Super Admin</h2>
          <p className="console-sub">
            Multi-tenant registry, commercial ledger, and shop provisioning.
          </p>
        </div>
        <span className="console-pill">
          {`${data?.totals?.active ?? "–"} / ${data?.totals?.businesses ?? "–"} shops active`}
        </span>
      </div>

      {loading && <Spinner label="Loading tenants…" />}

      {data && (
        <>
          <div className="console-note">
            <strong>Platform totals:</strong> {data.totals.users} users ·{" "}
            {fmtMoney(data.totals.sales_total)} sales across{" "}
            {data.totals.businesses} shops · AI usage so far: $
            {data.totals.ai_cost_usd.toFixed(6)}
          </div>

          <div className="console-card console-ai-toggle">
            <div className="console-ai-toggle__text">
              <h3 className="console-card__title">AI Assistant</h3>
              <p className="console-card__sub">
                Natural-language questions (English / Urdu / Roman Urdu) for every
                shop. Requires the <code>pos-ai</code> engine and an OpenAI key on
                the server.
              </p>
            </div>
            <span style={{ flex: 1 }} />
            <span className={`console-ai-toggle__state${aiEnabled ? " console-ai-toggle__state--on" : ""}`}>
              {aiSettings.loading ? "…" : aiEnabled ? "On" : "Off"}
            </span>
            <button type="button" role="switch" aria-checked={aiEnabled}
              aria-label="Toggle AI assistant"
              className={`console-switch${aiEnabled ? " console-switch--on" : ""}`}
              disabled={aiBusy || aiSettings.loading}
              onClick={toggleAi}>
              <span className="console-switch__thumb" />
            </button>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Shop</th>
                  <th className="num">Users</th>
                  <th className="num">Products</th>
                  <th className="num">Sales</th>
                  <th className="num">Sales total</th>
                  <th className="num">AI questions</th>
                  <th className="num">AI cost</th>
                  <th>Status</th>
                  <th className="num">Actions</th>
                </tr>
              </thead>
              <tbody>
                {data.businesses.map((b) => (
                  <tr key={b.id}>
                    <td><div className="console-shop">{b.name}</div></td>
                    <td className="num">{b.users}</td>
                    <td className="num">{b.products}</td>
                    <td className="num">{b.sales}</td>
                    <td className="num">{fmtMoney(b.sales_total)}</td>
                    <td className="num">{b.ai_requests}</td>
                    <td className="num">${b.ai_cost_usd.toFixed(6)}</td>
                    <td>
                      <span className={b.is_active ? "console-status" : "console-status console-status--off"}>
                        {b.is_active ? "Active" : "Deactivated"}
                      </span>
                    </td>
                    <td className="num console-actions">
                      <button className="console-btn" onClick={() => openDetail(b)}>
                        {detailId === b.id && !detail ? "…" : "View"}
                      </button>
                      <button
                        className={b.is_active ? "console-btn console-btn--danger" : "console-btn console-btn--solid"}
                        disabled={toggling === b.id}
                        onClick={() => toggleActive(b)}>
                        {toggling === b.id ? <Spinner size={12} />
                          : b.is_active ? "Deactivate" : "Activate"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {detailId && !detail && <Spinner label="Loading shop details…" />}

          {detail && (
            <div className="console-card">
              <div className="console-card__head">
                <h3 className="console-card__title">{detail.business.name}</h3>
                <span className="console-card__meta">
                  Owner: <strong>{detail.owner?.username ?? "—"}</strong>
                  {detail.owner?.display_name && detail.owner.display_name !== detail.owner.username
                    ? ` (${detail.owner.display_name})` : ""}
                  {" · "}{detail.users.length} users · AI: {detail.ai.requests} questions,
                  ${detail.ai.cost_usd.toFixed(6)}, {detail.ai.tokens.toLocaleString()} tokens
                </span>
                <span style={{ flex: 1 }} />
                <button className="console-btn console-btn--solid" onClick={() => {
                  setActingBusiness(detail.business.id);
                  localStorage.setItem("actingBusiness", String(detail.business.id));
                  window.location.href = "/dashboard";
                }}>
                  Browse this shop
                </button>
                <button className="console-btn" onClick={() => { setDetail(null); setDetailId(null); }}>
                  Close
                </button>
              </div>

              <div className="console-section">Users</div>
              <table className="data-table">
                <thead><tr><th>Username</th><th>Name</th><th>Role</th><th>Status</th></tr></thead>
                <tbody>
                  {detail.users.map((u) => (
                    <tr key={u.id}>
                      <td>{u.username}</td>
                      <td>{u.display_name}</td>
                      <td>{u.role}</td>
                      <td>{u.is_active ? "Active" : "Disabled"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>

              <div className="console-section">
                AI questions sent by this shop ({detail.aiLog.length})
              </div>
              {detail.aiLog.length === 0 ? (
                <div className="muted" style={{ fontSize: ".82rem" }}>No AI questions recorded yet.</div>
              ) : (
                <div className="console-scroll">
                  <table className="data-table">
                    <thead>
                      <tr><th>When</th><th>Who</th><th>Question</th>
                        <th>Tokens</th><th>Cost</th><th>Cached</th></tr>
                    </thead>
                    <tbody>
                      {detail.aiLog.map((r, i) => (
                        <tr key={i}>
                          <td style={{ whiteSpace: "nowrap" }}>{(r.ts || "").replace("T", " ").slice(0, 19)}</td>
                          <td>{r.username || "—"}</td>
                          <td>
                            {r.question}
                            {r.error && <span style={{ color: "#b91c1c" }}> (error: {r.error})</span>}
                            {r.sql && (
                              <details style={{ marginTop: 4 }}>
                                <summary style={{ fontSize: ".72rem", cursor: "pointer" }}>SQL used</summary>
                                <pre style={{ fontSize: ".72rem", whiteSpace: "pre-wrap" }}>{r.sql}</pre>
                              </details>
                            )}
                          </td>
                          <td style={{ whiteSpace: "nowrap" }}>{r.tokens_in}+{r.tokens_out}</td>
                          <td style={{ whiteSpace: "nowrap" }}>${(r.cost_usd ?? 0).toFixed(6)}</td>
                          <td>{r.cached ? "yes" : "no"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <div className="console-section">Database schema (this shop's data)</div>
              <div className="schema-grid">
                {detail.schema.map((t) => (
                  <div key={t.name} className="schema-card">
                    <div className="schema-card__head">
                      <span className="schema-card__name">{t.name}</span>
                    <span className="schema-card__rows">{t.rows} rows</span>
                    </div>
                    <div className="schema-card__cols">
                      {t.columns.join(" · ")}
                    </div>
                  </div>
                ))}
              </div>
              {detail.builder_lists.length > 0 && (
                <>
                  <h4 className="console-eyebrow" style={{ margin: "14px 0 6px" }}>Builder lists</h4>
                  <div className="muted" style={{ fontSize: ".82rem" }}>
                    {detail.builder_lists.map((l) =>
                      `${l.name}${l.is_archived ? " (archived)" : ""}`).join(" · ")}
                  </div>
                </>
              )}
            </div>
          )}

          <div className="console-card">
            <h3 className="console-card__title">Onboard a new shop</h3>
            <p className="console-card__sub">
              Provision a fresh tenant ledger and its primary owner account.
            </p>
            <form className="console-form" onSubmit={createShop}>
              <label>
                Shop name
                <input required placeholder="Shop name" value={form.name}
                  onChange={set("name")} />
              </label>
              <label>
                Owner username
                <input required placeholder="Owner username (no spaces)"
                  value={form.owner_username} onChange={set("owner_username")} />
              </label>
              <label>
                Owner display name (optional)
                <input placeholder="Owner display name (optional)"
                  value={form.owner_display_name} onChange={set("owner_display_name")} />
              </label>
              <label>
                Owner password
                <input required type="password" minLength={8}
                  placeholder="Owner password (min 8 chars)"
                  value={form.owner_password} onChange={set("owner_password")} />
              </label>
              <div className="console-form__wide">
                <button className="console-btn console-btn--solid" type="submit"
                  disabled={creating}>
                  {creating ? "Creating..." : "Create shop + owner"}
                </button>
              </div>
            </form>
          </div>
        </>
      )}
    </>
  );
}