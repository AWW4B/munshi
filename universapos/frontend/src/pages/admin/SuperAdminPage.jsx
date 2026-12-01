import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { useResource } from "../../hooks/useResource";
import { formatDateTime } from "../../lib/format";

/**
 * Website server console: the shop accounts held on this server. Account details and AI use only;
 * platform accounts never see a shop's records or figures.
 */
export default function SuperAdminPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const { data, loading, error, refetch } = useResource(() => endpoints.superOverview(), []);
  const ai = useResource(() => endpoints.getSettings(), []);
  const [detail, setDetail] = useState(null);
  const aiOn = String(ai.data?.ai_enabled ?? "0") === "1";

  const run = async (work, message) => {
    try {
      await work();
      toast.success(message);
    } catch (err) {
      toast.error(err.message);
    }
  };
  const open = async (id) => {
    try {
      setDetail(await endpoints.superBusinessDetail(id));
    } catch (err) {
      toast.error(err.message);
    }
  };
  const toggle = async (shop) => {
    if (shop.is_active && !(await confirm({ title: `Switch off ${shop.name}?`, message: "Its people are signed out and cannot sign in here.", confirmLabel: "Switch off", danger: true }))) return;
    await run(async () => { await endpoints.superSetBusinessActive(shop.id, !shop.is_active); await refetch(); }, "Saved");
  };

  if (loading && !data) return <Spinner label="Loading shops…" />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  return (
    <div className="console-stack">
      <div className="page-head">
        <h2 className="grow">Shops on this server</h2>
        <span className="tag">{data.totals.active} of {data.totals.businesses} active</span>
      </div>
      <p className="muted">
        {data.totals.users} accounts · AI cost USD {data.totals.ai_cost_usd.toFixed(4)}. Shops made in the desktop app keep their
        records on their own computer; they are listed on the online platform page.
      </p>
      <div className="card">
        <div className="card__head">
          <h3>AI assistant on this server: {ai.loading ? "…" : aiOn ? "on" : "off"}</h3>
          <Button variant="ghost" disabled={ai.loading} onClick={() => run(async () => {
            await endpoints.updateSettings({ ai_enabled: aiOn ? "0" : "1" });
            await ai.refetch();
          }, "Saved")}>{aiOn ? "Switch the assistant off" : "Switch the assistant on"}</Button>
        </div>
      </div>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Shop</th><th>Created</th><th>Accounts</th><th>AI requests</th><th>AI cost (USD)</th><th>Status</th><th /></tr></thead>
          <tbody>
            {data.businesses.map((shop) => (
              <tr key={shop.id}>
                <td>{shop.name}</td><td>{formatDateTime(shop.created_at)}</td><td>{shop.users}</td>
                <td>{shop.ai_requests}</td><td>{shop.ai_cost_usd.toFixed(4)}</td>
                <td><span className={`tag ${shop.is_active ? "tag--ok" : "tag--danger"}`}>{shop.is_active ? "active" : "off"}</span></td>
                <td><div className="table-actions">
                  <Button variant="ghost" size="sm" aria-label={`View ${shop.name}`} onClick={() => open(shop.id)}>View</Button>
                  {shop.id !== 1 && <Button variant="ghost" size="sm" onClick={() => toggle(shop)}>{shop.is_active ? "Switch off" : "Switch on"}</Button>}
                </div></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {detail && (
        <div className="card">
          <div className="card__head"><h3>{detail.business.name}</h3><Button variant="ghost" size="sm" onClick={() => setDetail(null)}>Close</Button></div>
          <p className="muted">{detail.ai.requests} AI requests, {detail.ai.tokens.toLocaleString()} tokens, USD {detail.ai.cost_usd.toFixed(4)}</p>
          {detail.users.length === 0 ? <EmptyState title="No accounts" /> : (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Username</th><th>Name</th><th>Role</th><th>Status</th></tr></thead>
                <tbody>{detail.users.map((u) => <tr key={u.id}><td>{u.username}</td><td>{u.display_name}</td><td>{u.role}</td><td>{u.is_active ? "active" : "off"}</td></tr>)}</tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
