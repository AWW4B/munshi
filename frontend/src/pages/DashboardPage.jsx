import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useAuth } from "../context/AuthContext";
import { useSettings } from "../context/SettingsContext";
import { ErrorBanner } from "../components/ui/Feedback";
import { Icon } from "../components/ui/Icon";
import { PageHeader, KpiGrid } from "../components/ui/Layout";

const dayKey = (d) => d.toISOString().slice(0, 10);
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

export default function DashboardPage() {
  const { money } = useSettings();
  const [rangeDays, setRangeDays] = useState(14);
  const { user } = useAuth();
  // Cashiers may not see profit; showing them zeros would read as a real figure.
  const seesProfit = user?.role !== "cashier";

  const dash = useResource(() => endpoints.dashboard());
  // Reports are refused to cashiers: do not ask, and do not draw an empty chart.
  const summary = useResource(() =>
    endpoints.reportSummary({ from_d: dayKey(daysAgo(29)), to_d: dayKey(new Date()) }),
    [seesProfit], { enabled: seesProfit },
  );
  const series = useResource(
    () =>
      endpoints.reportSales({
        from_d: dayKey(daysAgo(rangeDays - 1)),
        to_d: dayKey(new Date()),
      }),
    [rangeDays], { enabled: seesProfit },
  );

  // All hooks must run unconditionally on every render — keep them above
  // the loading/error early-returns (React error #310).
  const chartItems = useMemo(() => {
    const byPeriod = Object.fromEntries(
      (series.data?.items ?? []).map((r) => [r.period, r]),
    );
    return Array.from({ length: rangeDays }, (_, i) => {
      const key = dayKey(daysAgo(rangeDays - 1 - i));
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
            <Link className="btn btn--sm" to="/products">Add product</Link>
          </>
        )}
      />

      <KpiGrid>
        <div className="card kpi">
          <div className="kpi__label"><Icon name="sales" size={16} /> Revenue today</div>
          <div className="kpi__value">{money(data.sales_today)}</div>
          <div className="kpi__hint muted">{data.count_today} transactions</div>
        </div>
        <div className="card kpi">
          <div className="kpi__label"><Icon name="reports" size={16} /> This month</div>
          <div className="kpi__value">{money(data.sales_month)}</div>
          <div className="kpi__hint muted">Sales to date</div>
        </div>
        {seesProfit && (<>
        <div className="card kpi">
          <div className="kpi__label"><Icon name="stock" size={16} /> Gross profit · 30d</div>
          <div className="kpi__value">
            {summary.loading ? "—" : money(summaryData?.gross_profit ?? 0)}
          </div>
          <div className="kpi__hint muted">
            {summary.loading ? "" : `${summaryData?.orders ?? 0} orders`}
          </div>
        </div>
        <div className="card kpi">
          <div className="kpi__label"><Icon name="expenses" size={16} /> Net profit · 30d</div>
          <div className="kpi__value">
            {summary.loading ? "—" : money(summaryData?.net_profit ?? 0)}
          </div>
          <div className="kpi__hint muted">
            Expenses {summary.loading ? "" : money(summaryData?.expenses ?? 0)}
          </div>
        </div>
        </>)}
      </KpiGrid>

      {seesProfit && <section className="card">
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
            <h3>Recent sales</h3>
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
            <Link className="card__link" to="/products">Manage products</Link>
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
