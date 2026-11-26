import { useCallback, useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { Spinner } from "../../components/ui/Feedback";

const fmtCost = (usd) => `$${Number(usd ?? 0).toFixed(6)}`;
const fmtWhen = (ts) => (ts || "").replace("T", " ").slice(0, 19);
const fmtTarget = (a) => {
  if (!a.db_kind) return "Not connected yet";
  const kind = { sqlite: "SQLite file", mysql: "MySQL", postgres: "PostgreSQL" }[
    a.db_kind
  ] || a.db_kind;
  return a.db_target ? `${kind} — ${a.db_target}` : kind;
};

/**
 * Platform Console -> AI Agents. Supervision surface for the standalone
 * pos-agent product: AI-only accounts (not POS tenants) that use the
 * platform's LLM key against their own databases.
 */
export default function AdminAgentsPage() {
  const [data, setData] = useState(null);
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    endpoints
      .agentList()
      .then(setData)
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const openDetail = (id) => {
    setBusy(true);
    endpoints
      .agentDetail(id)
      .then(setDetail)
      .catch((err) => setError(err.message))
      .finally(() => setBusy(false));
  };

  const toggleActive = async (a) => {
    setBusy(true);
    try {
      await endpoints.agentSetActive(a.id, !a.is_active);
      setDetail(null);
      load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (error)
    return (
      <div className="empty">
        <div className="empty__title">{error}</div>
      </div>
    );
  if (!data) return <Spinner label="Loading AI agents..." />;

  const { items, totals } = data;
  return (
    <div>
      <div className="console-head">
        <div className="console-head__row">
        <h2 className="console-title">AI Agents</h2>
        <span className="console-meta">{totals.agents} agents</span>
        <span className="console-meta">{totals.active} active</span>
        <span className="console-meta">
          {totals.questions} questions · {totals.tokens.toLocaleString()} tokens
          · {fmtCost(totals.cost_usd)}
        </span>
          <span style={{ flex: 1 }} />
          {detail && (
            <button className="console-btn" onClick={() => setDetail(null)}>
              Back to list
            </button>
          )}
        </div>
        <span className="console-pill">
          {totals.active} / {totals.agents} active
        </span>
      </div>

      {!detail &&
        (items.length === 0 ? (
          <div className="empty">
            <div className="empty__title">
              No AI agents have signed up yet.
            </div>
            <p className="muted">
              Standalone pos-agent customers appear here automatically when
              they create an AI account from the agent app.
            </p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Store / agent</th>
                  <th>Database</th>
                  <th>Status</th>
                  <th className="num">Questions</th>
                  <th className="num">Tokens</th>
                  <th className="num">Cost</th>
                  <th className="num">Last seen</th>
                  <th className="num">Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((a) => (
                  <tr key={a.id}>
                    <td>
                      <div className="console-shop">{a.name}</div>
                      <div className="console-shop__sub">
                        {a.username}
                        {a.email ? ` · ${a.email}` : ""}
                      </div>
                    </td>
                    <td><div className="console-db">{fmtTarget(a)}</div></td>
                    <td>
                      <span className={a.is_active ? "console-status" : "console-status console-status--off"}>
                        {a.is_active ? "Active" : "Deactivated"}
                      </span>
                    </td>
                    <td className="num">{a.questions}</td>
                    <td className="num">{a.tokens.toLocaleString()}</td>
                    <td className="num">{fmtCost(a.cost_usd)}</td>
                    <td className="num">
                      {fmtWhen(a.last_seen) || "—"}
                    </td>
                    <td className="num console-actions">
                      <button className="console-btn" disabled={busy}
                        onClick={() => openDetail(a.id)}>
                        View
                      </button>
                      <button
                        className={a.is_active ? "console-btn console-btn--danger" : "console-btn console-btn--solid"}
                        disabled={busy}
                        onClick={() => toggleActive(a)}
                      >
                        {a.is_active ? "Deactivate" : "Activate"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}

      {detail && (
        <div>
          <div className="console-card">
            <h3 className="console-card__title">{detail.agent.name}</h3>
            <p className="console-card__meta">
              {detail.agent.username}
              {detail.agent.email ? ` · ${detail.agent.email}` : ""} · created{" "}
              {fmtWhen(detail.agent.created_at)} · last seen{" "}
              {fmtWhen(detail.agent.last_seen) || "never"}
            </p>
            <p style={{ margin: "4px 0" }}>
              <strong>Database:</strong> {fmtTarget(detail.agent)}
            </p>
            <p style={{ margin: "4px 0" }}>
              <strong>Platform AI usage:</strong> {detail.agent.questions}{" "}
              questions · {detail.agent.tokens.toLocaleString()} tokens ·{" "}
              {fmtCost(detail.agent.cost_usd)}
            </p>
            <button
              className={detail.agent.is_active ? "console-btn console-btn--danger" : "console-btn console-btn--solid"}
              disabled={busy}
              onClick={() => toggleActive(detail.agent)}
            >
              {detail.agent.is_active
                ? "Deactivate (revokes token)"
                : "Activate"}
            </button>
          </div>

          <div className="console-section">
            Recent AI usage ({detail.recent.length})
          </div>
          {detail.recent.length === 0 ? (
            <div className="empty">
              <div className="empty__title">
                No platform-AI calls recorded for this agent yet.
              </div>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Stage</th>
                    <th>Question</th>
                    <th>Tokens</th>
                    <th>Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.recent.map((r, i) => (
                    <tr key={i}>
                      <td style={{ whiteSpace: "nowrap" }}>{fmtWhen(r.ts)}</td>
                      <td>
                        {r.stage === "agent-sql" ? "SQL generation" : "Answer"}
                      </td>
                      <td>
                        {r.question}
                        {r.error && (
                          <span style={{ color: "var(--danger)" }}>
                            {" "}
                            (error: {r.error})
                          </span>
                        )}
                      </td>
                      <td style={{ whiteSpace: "nowrap" }}>
                        {r.tokens_in}+{r.tokens_out}
                      </td>
                      <td style={{ whiteSpace: "nowrap" }}>
                        {fmtCost(r.cost_usd)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}