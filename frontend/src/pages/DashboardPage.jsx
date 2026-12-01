import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useAuth } from "../context/AuthContext";
import { useSettings } from "../context/SettingsContext";
import { ErrorBanner, Spinner } from "../components/ui/Feedback";
import { count, daysAgo, formatDateTime, formatDay, formatTime, localDay } from "../lib/format";
import { stockState } from "../lib/status";
import { PageHeader } from "../components/ui/Layout";

/** One bar per day with its value; days before the first sale are marked, not drawn as zeros. */
function DayChart({ items }) {
  const width = 1060;
  const slot = width / items.length;
  const bar = Math.min(48, slot * 0.64);
  const max = Math.max(...items.map((d) => d.revenue), 1);
  const first = items.findIndex((d) => d.revenue > 0);
  const every = items.length > 14 ? 5 : 1;
  return (
    <svg className="day-chart" viewBox={`0 0 ${width} 192`} role="img" aria-label="Sales per day">
      {first >= 3 && (
        <>
          <rect x="0" y="24" width={first * slot - 4} height="136" rx="6" fill="var(--tint)" />
          <text x={(first * slot) / 2} y="96" textAnchor="middle">
            No sales recorded before {formatDay(items[first].period, true)}
          </text>
        </>
      )}
      <line x1="0" x2={width} y1="160" y2="160" stroke="#c5cdd8" />
      {items.map((d, i) => {
        const height = d.revenue > 0 ? Math.max((d.revenue / max) * 128, 3) : 0;
        const x = i * slot + (slot - bar) / 2;
        const today = d.period === localDay();
        return (
          <g key={d.period}>
            <title>{`${formatDay(d.period)}: ${d.revenue.toLocaleString("en-US")}, ${count(d.orders, "bill")}`}</title>
            <rect className={`bar${today ? " bar--open" : ""}`} x={x} y={160 - height} width={bar} height={height} rx="3" />
            {d.revenue > 0 && items.length <= 14 && (
              <text className="value" x={x + bar / 2} y={152 - height} textAnchor="middle">
                {d.revenue.toLocaleString("en-US")}
              </text>
            )}
            {(i % every === 0) && (
              <text x={x + bar / 2} y="182" textAnchor="middle">{formatDay(d.period, true)}</text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

function Figure({ to, label, value, note, big }) {
  return (
    <Link className="figure" to={to}>
      <span className="figure__label"><span>{label}</span><span aria-hidden="true">›</span></span>
      <span className={`figure__value${big ? " figure__value--big" : ""}`}>{value}</span>
      <span className="figure__note">{note}</span>
    </Link>
  );
}

function attention(data, owner) {
  const rows = data.low_stock.slice(0, 4).map((p) => {
    const state = stockState(p);
    return {
      key: `p${p.id}`, to: "/products", action: "View",
      text: <>{p.name} <span className={state?.label === "Out" ? "bad-text" : "warn-text"}>
        · {state?.label === "Out" ? "Out" : `${p.stock_qty} left`}</span></>,
    };
  });
  if (data.low_stock.length > 4) {
    rows.push({ key: "more", to: "/products", action: "See all", text: "More products are running low" });
  }
  if (!owner && data.held_sales > 0) {
    rows.unshift({ key: "held", to: "/pos", action: "Resume", text: `${count(data.held_sales, "held sale")}` });
  }
  (data.waiting_orders ?? []).forEach((o) => rows.push({
    key: `o${o.id}`, to: "/purchases", action: "Receive",
    text: `PO-${o.id}: ${o.received} of ${o.ordered} received${o.supplier ? `, ${o.supplier}` : ""}`,
  }));
  if (owner && (!data.last_backup || data.last_backup.slice(0, 10) < daysAgo(2))) {
    rows.push({
      key: "backup", to: "/backups", action: "Back up",
      text: data.last_backup ? `Last backup ${formatDateTime(data.last_backup)}` : "No backup yet",
    });
  }
  return rows;
}

export default function DashboardPage() {
  const { money } = useSettings();
  const [rangeDays, setRangeDays] = useState(7);
  const { user } = useAuth();
  // Only the Owner sees the shop's money and profit; staff see their own shift and sales.
  const owner = user?.role === "owner";

  const dash = useResource(() => endpoints.dashboard());
  const series = useResource(
    () => endpoints.reportSales({ from_d: daysAgo(rangeDays - 1), to_d: localDay() }),
    [rangeDays], { enabled: owner },
  );

  // All hooks must run unconditionally on every render, above the early returns.
  const chartItems = useMemo(() => {
    const byPeriod = Object.fromEntries((series.data?.items ?? []).map((r) => [r.period, r]));
    return Array.from({ length: rangeDays }, (_, i) => {
      const key = daysAgo(rangeDays - 1 - i);
      return { period: key, revenue: byPeriod[key]?.revenue ?? 0, orders: byPeriod[key]?.orders ?? 0 };
    });
  }, [series.data, rangeDays]);

  if (dash.loading) return <Spinner />;
  if (dash.error) return <ErrorBanner error={dash.error} onRetry={dash.refetch} />;
  const data = dash.data;
  const usual = data.usual_day;
  const profit = data.profit_30;
  const rows = attention(data, owner);
  const suppliers = data.owed_suppliers ?? [];
  const total = chartItems.reduce((sum, d) => sum + d.revenue, 0);
  const today = new Date();

  return (
    <>
      <PageHeader
        title="Today"
        subtitle={`${today.toLocaleDateString("en-GB", { weekday: "long" })}, ${formatDay(localDay(today))}`}
        actions={<Link className="btn btn--primary" to="/pos">New sale</Link>}
      />

      <div className="figures">
        <Figure big to="/sales" label={owner ? "Sales today" : "My sales today"} value={money(data.sales_today)}
          note={`${count(data.count_today, "bill")} so far${usual
            ? `. A usual trading day: ${money(usual.average)} (average of ${count(usual.days, "day")}, ${
              formatDay(usual.from, true)} to ${formatDay(usual.to, true)})` : ""}`} />
        {owner ? (
          <Figure big to="/cash" label="Cash in drawer" value={money(data.expected_cash)}
            note={data.open_shifts ? `${data.open_shifts === 1 ? "Shift" : `${data.open_shifts} shifts`} open since ${
              formatTime(data.drawer_since)}` : "No open shift"} />
        ) : (
          <Figure big to="/cash" label="My drawer should hold"
            value={data.shift ? money(data.shift.expected) : "No open shift"}
            note={data.shift ? `Open since ${formatDateTime(data.shift.opened_at)}` : "Open your shift"} />
        )}
      </div>

      {owner && (
        <div className="figures">
          <Figure to="/customers" label="Customers owe you" value={money(data.receivables)}
            note={data.owed_bills ? count(data.owed_bills, "unpaid bill") : "Nothing to collect"} />
          <Figure to="/suppliers" label="You owe suppliers" value={money(data.payables)}
            note={suppliers.length > 2 ? `${suppliers[0]} and ${suppliers.length - 1} others`
              : suppliers.join(", ") || "Nothing to pay"} />
        </div>
      )}

      <div className="halves">
        {owner && profit && (
          <section>
            <h3>Profit, last 30 days</h3>
            <dl className="statement">
              <div><dt>Sales profit</dt><dd>{money(profit.gross_profit)}</dd></div>
              <div><dt>Other income</dt><dd>+ {money(profit.other_income)}</dd></div>
              <div><dt>Expenses</dt><dd>− {money(profit.expenses)}</dd></div>
              <div className={`total${profit.net_profit < 0 ? " money-bad" : ""}`}>
                <dt>{profit.net_profit < 0 ? "Net loss" : "Net profit"}</dt>
                <dd>{money(Math.abs(profit.net_profit))}</dd>
              </div>
            </dl>
          </section>
        )}
        <section>
          <h3>Needs attention</h3>
          {rows.length === 0 ? <p className="muted">Nothing needs you right now.</p> : (
            <ul className="attention">
              {rows.map((row) => (
                <li key={row.key}><span>{row.text}</span><Link to={row.to}>{row.action}</Link></li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {owner && (
        <section>
          <div className="section-head">
            <h3>Sales per day <span className="muted">· {rangeDays} days: {money(total)}</span></h3>
            <div className="segmented" role="group" aria-label="Chart period">
              {[7, 14, 30].map((d) => (
                <button key={d} type="button" aria-pressed={rangeDays === d} onClick={() => setRangeDays(d)}>
                  {d} days
                </button>
              ))}
            </div>
          </div>
          {total > 0 ? <DayChart items={chartItems} />
            : <p className="muted">No sales in this period. <Link to="/pos">Make a sale</Link>.</p>}
        </section>
      )}
    </>
  );
}
