import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useAuth } from "../context/AuthContext";
import { useSettings } from "../context/SettingsContext";
import { ErrorBanner } from "../components/ui/Feedback";
import { Icon } from "../components/ui/Icon";
import { formatDateTime, localDay } from "../lib/format";
import { PageHeader, KpiGrid } from "../components/ui/Layout";

const daysAgo = (n) => {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return d;
};

/** Loading placeholder that mirrors the dashboard layout. */
function DashboardSkeleton() {
  return (
    <>
      <div className="page-head">
        <div>
          <div className="skeleton skeleton--text" style={{ width: 180, height: 22 }} />
          <div className="skeleton skeleton--text" style={{ width: 260 }} />
        </div>
      </div>
      <KpiGrid>
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="skeleton skeleton--kpi" />
        ))}
      </KpiGrid>
      <div className="card">
        <div className="skeleton skeleton--text" style={{ width: 160 }} />
        <div className="skeleton skeleton--row" style={{ height: 160 }} />
      </div>
    </>
  );
}

/** Compact SVG bar chart of revenue per day. */
function RevenueChart({ items, money }) {
  const width = 640;
  const height = 180;
  const pad = { top: 12, bottom: 22, left: 8, right: 8 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;
  const max = Math.max(...items.map((d) => d.revenue), 1);
  const bw = innerW / Math.max(items.length, 1);

  return (
    <svg
      className="chart"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label="Revenue per day"
      style={{ height, width: "100%" }}
    >
      <line className="chart__axis" x1={pad.left} x2={width - pad.right}
        y1={pad.top + innerH * 0.5} y2={pad.top + innerH * 0.5} strokeDasharray="3 4" />
      {items.map((d, i) => {
        const h = Math.max((d.revenue / max) * innerH, d.revenue > 0 ? 3 : 1);
        const x = pad.left + i * bw + bw * 0.18;
        const y = pad.top + innerH - h;
        return (
          <g key={d.period}>
            <rect className="chart__bar" x={x} y={y} width={bw * 0.64} height={h} rx={3}>
              <title>{`${d.period}: ${money(d.revenue)} · ${d.orders} orders`}</title>
            </rect>
            {(items.length <= 14 || i % 5 === 0) && (
              <text className="chart__label" x={x + bw * 0.32}
                y={height - 6} textAnchor="middle">
                {d.period.slice(5)}
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

function Kpi({ icon, label, value, hint }) {
  return (
    <div className="card kpi">
      <div className="kpi__label"><Icon name={icon} size={16} /> {label}</div>
      <div className="kpi__value">{value}</div>
      <div className="kpi__hint muted">{hint}</div>
    </div>
  );
}

export default function DashboardPage() {
  const { money } = useSettings();
  const [rangeDays, setRangeDays] = useState(14);
  const { user } = useAuth();
  // Only the Owner sees the shop's money and profit; staff see their own shift and sales.
  const owner = user?.role === "owner";
  const keepsProducts = user?.role !== "cashier";

  const dash = useResource(() => endpoints.dashboard());
  const summary = useResource(() =>
    endpoints.reportSummary({ from_d: localDay(daysAgo(29)), to_d: localDay(new Date()) }),
    [owner], { enabled: owner },
  );
  const series = useResource(
    () =>
      endpoints.reportSales({
        from_d: localDay(daysAgo(rangeDays - 1)),
        to_d: localDay(new Date()),
      }),
    [rangeDays], { enabled: owner },
  );

  const online = useResource(() => endpoints.dashboardOnline(), [owner], { enabled: owner });

  // All hooks must run unconditionally on every render — keep them above
  // the loading/error early-returns (React error #310).
  const chartItems = useMemo(() => {
    const byPeriod = Object.fromEntries(
      (series.data?.items ?? []).map((r) => [r.period, r]),
    );
    return Array.from({ length: rangeDays }, (_, i) => {
      const key = localDay(daysAgo(rangeDays - 1 - i));
      const row = byPeriod[key];
      return { period: key, revenue: row?.revenue ?? 0, orders: row?.orders ?? 0 };
    });
  }, [series.data, rangeDays]);

  if (dash.loading) return <DashboardSkeleton />;
  if (dash.error) return <ErrorBanner error={dash.error} onRetry={dash.refetch} />;
  const data = dash.data;

  const summaryData = summary.data;

  return (
    <>
      <PageHeader
        title="Dashboard"
        subtitle={new Date().toLocaleDateString(undefined, {
          weekday: "long", year: "numeric", month: "long", day: "numeric",
        })}
        actions={(
          <>
            <Link className="btn btn--primary btn--sm" to="/pos">
              <Icon name="pos" size={14} /> New sale
            </Link>
            {keepsProducts && <Link className="btn btn--sm" to="/products">Add product</Link>}
          </>
        )}
      />

      <KpiGrid>
        <Kpi icon="sales" label={owner ? "Revenue today" : "My sales today"} value={money(data.sales_today)}
          hint={`${data.count_today} transactions`} />
        <Kpi icon="expenses" label={owner ? "Cash in open drawers" : "My drawer should hold"}
          value={owner ? money(data.expected_cash) : data.shift ? money(data.shift.expected) : "No open shift"}
          hint={<Link to="/cash">{owner ? `${data.open_shifts} open shift(s)` : data.shift
            ? `Open since ${formatDateTime(data.shift.opened_at)}` : "Open your shift"}</Link>} />
        <Kpi icon="pos" label="Held sales" value={data.held_sales} hint={<Link to="/pos">Resume from New sale</Link>} />
        {owner && (<>
          <Kpi icon="reports" label="Profit today" value={money(data.profit_today)} hint="After expenses and other income" />
          <Kpi icon="reports" label="This month" value={money(data.sales_month)} hint="Sales to date" />
          <Kpi icon="stock" label="Gross profit · 30d" value={summary.loading ? "—" : money(summaryData?.gross_profit ?? 0)}
            hint={summary.loading ? "" : `${summaryData?.orders ?? 0} orders`} />
          <Kpi icon="expenses" label="Net profit · 30d" value={summary.loading ? "—" : money(summaryData?.net_profit ?? 0)}
            hint={`Expenses ${summary.loading ? "" : money(summaryData?.expenses ?? 0)}`} />
          <Kpi icon="sales" label="Customers owe" value={money(data.receivables)} hint={<Link to="/reports">Reports, Outstanding</Link>} />
          <Kpi icon="stock" label="You owe suppliers" value={money(data.payables)} hint={<Link to="/suppliers">Suppliers</Link>} />
        </>)}
      </KpiGrid>

      {owner && (
        <section className="card" aria-label="Shop status">
          <div className="card__head"><h3>Shop status</h3></div>
          <table className="data-table">
            <tbody>
              <tr><td>Online service</td><td role="status">{online.loading ? "Checking…" : online.data?.online
                ? "Connected" : "Offline. Selling works; the assistant and phones away from this network do not."}</td></tr>
              <tr><td>Assistant use (this shop)</td><td>{online.loading ? "Checking…" : online.data?.cost_usd == null
                ? (online.data?.online ? "Not requested yet" : "Not available offline")
                : `${online.data.calls} requests, USD ${Number(online.data.cost_usd).toFixed(4)}`}</td></tr>
              <tr><td><Link to="/phones">Paired phones</Link></td><td>{data.phones}</td></tr>
              <tr><td><Link to="/backups">Last backup</Link></td><td>{data.last_backup ? formatDateTime(data.last_backup) : "None yet"}</td></tr>
            </tbody>
          </table>
        </section>
      )}

      {owner && <section className="card">
        <div className="card__head">
          <h3>Revenue · last {rangeDays} days</h3>
          <div className="segmented" role="group" aria-label="Chart period">
            {[7, 14, 30].map((d) => (
              <button key={d} aria-pressed={rangeDays === d}
                onClick={() => setRangeDays(d)}>
                {d}d
              </button>
            ))}
          </div>
        </div>
        {chartItems.some((d) => d.revenue > 0) ? (
          <RevenueChart items={chartItems} money={money} />
        ) : (
          <div className="empty">
            <Icon name="reports" size={28} className="empty__icon" />
            <div className="empty__title">No sales in this period</div>
            <div>Completed sales will appear here as a daily trend.</div>
          </div>
        )}
      </section>}

      <div className="two-column">
        <section className="card">
          <div className="card__head">
            <h3>{owner ? "Recent sales" : "My recent sales"}</h3>
            <Link className="card__link" to="/sales">View all</Link>
          </div>
          {data.recent_sales.length === 0 ? (
            <div className="empty">
              <Icon name="pos" size={28} className="empty__icon" />
              <div className="empty__title">No sales yet</div>
              <div>Open the <Link to="/pos">Sale</Link> screen to start.</div>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr><th>Receipt</th><th>Customer</th><th className="num">Total</th></tr>
                </thead>
                <tbody>
                  {data.recent_sales.map((sale) => (
                    <tr key={sale.id}>
                      <td><Link to="/sales">{sale.receipt_no}</Link></td>
                      <td>{sale.customer || "Walk-in"}</td>
                      <td className="num">{money(sale.total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card">
          <div className="card__head">
            <h3>Low stock</h3>
            {keepsProducts && <Link className="card__link" to="/products">Manage products</Link>}
          </div>
          {data.low_stock.length === 0 ? (
            <div className="empty">
              <Icon name="products" size={28} className="empty__icon" />
              <div className="empty__title">All stocked up</div>
              <div>Nothing is at or below its minimum level.</div>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr><th>Product</th><th className="num">Stock</th><th className="num">Min</th></tr>
                </thead>
                <tbody>
                  {data.low_stock.map((product) => (
                    <tr key={product.id}>
                      <td>{product.name}</td>
                      <td className="num">
                        <span className={`badge ${product.stock_qty <= 0 ? "badge--danger" : "badge--warning"}`}>
                          {product.stock_qty <= 0 ? "Out" : "Low"} · {product.stock_qty}
                        </span>
                      </td>
                      <td className="num">{product.min_stock}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
