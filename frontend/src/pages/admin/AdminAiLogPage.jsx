import { useEffect, useMemo, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { Spinner } from "../../components/ui/Feedback";

/** AI use across this server's shops: who, when, cost and errors. No question or answer text. */
export default function AdminAiLogPage() {
  const [log, setLog] = useState(null);
  const [names, setNames] = useState({});
  const [error, setError] = useState("");
  const [shop, setShop] = useState("");

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      endpoints.superAiLogAll(300),
      endpoints.superOverview().catch(() => null),
    ])
      .then(([l, overview]) => {
        if (cancelled) return;
        setLog(l);
        const map = {};
        for (const b of overview?.businesses ?? []) map[b.id] = b.name;
        setNames(map);
      })
      .catch((err) => !cancelled && setError(err.message));
    return () => { cancelled = true; };
  }, []);

  const items = useMemo(() => {
    if (!log) return [];
    return shop ? log.items.filter((r) => String(r.business_id) === shop)
                : log.items;
  }, [log, shop]);

  if (error) return <div className="empty"><div className="empty__title">{error}</div></div>;
  if (!log) return <Spinner label="Loading AI activity…" />;

  const totalCost = items.reduce((s, r) => s + (r.cost_usd ?? 0), 0);

  return (
    <div>
      <div className="console-head">
        <div className="console-head__row">
          <h2 className="console-title">AI Activity</h2>
        <span className="console-meta">{items.length} requests</span>
        <span className="console-meta">
          ${totalCost.toFixed(6)} total
        </span>
        <span style={{ flex: 1 }} />
        <select className="console-select" value={shop}
          onChange={(e) => setShop(e.target.value)} aria-label="Filter by shop">
          <option value="">All shops</option>
          {Object.entries(names).map(([id, name]) => (
            <option key={id} value={id}>{name}</option>
          ))}
        </select>
      </div>

      {items.length === 0 ? (
        <div className="empty">
          <div className="empty__title">No AI requests recorded yet.</div>
        </div>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>When</th>
                <th>Shop</th>
                <th>Asked by</th>
                <th>Language and problems</th>
                <th className="num">Tokens</th>
                <th className="num">Cost</th>
                <th>Cached</th>
              </tr>
            </thead>
            <tbody>
              {items.map((r, i) => (
                <tr key={i}>
                  <td className="console-when">
                    {(r.ts || "").replace("T", " ").slice(0, 19)}
                  </td>
                  <td>
                    <div className="console-shop">
                      {names[r.business_id] ?? `#${r.business_id}`}
                    </div>
                  </td>
                  <td>{r.username || "—"}</td>
                  <td>
                    {r.language && r.language !== "en" && (
                      <span className="console-lang">
                        {" "}({r.language})
                      </span>
                    )}
                    {r.error && (
                      <span style={{ color: "var(--danger)" }}>
                        {" "}(error: {r.error})
                      </span>
                    )}
                  </td>
                  <td className="num">
                    {r.tokens_in ?? 0}+{r.tokens_out ?? 0}
                  </td>
                  <td className="num">
                    ${(r.cost_usd ?? 0).toFixed(6)}
                  </td>
                  <td>{r.cached ? "yes" : "no"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      </div>
    </div>
  );
}
