import { useMemo, useState } from "react";
import { endpoints } from "../api/endpoints";
import { METHOD_NAMES, MOVE_NAMES } from "../components/ui/MethodSelect";
import { useResource } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { Spinner, ErrorBanner, EmptyState } from "../components/ui/Feedback";
import { Button } from "../components/ui/Button";
import { localDay } from "../lib/format";

const TABS = [
  ["summary", "Summary"],
  ["sales", "Sales"],
  ["products", "Top products"],
  ["outstanding", "Outstanding"],
  ["expenses", "Expenses"],
  ["cashflow", "Cash flow"],
  ["stock", "Stock"],
  ["custom", "Custom lists"],
];

function monthStartISO() {
  return localDay(new Date(new Date().getFullYear(), new Date().getMonth(), 1));
}

/** Reports & accounting: core reports plus per-list custom reports. */
export default function ReportsPage() {
  const { money } = useSettings();
  const [tab, setTab] = useState("summary");
  const [from, setFrom] = useState(monthStartISO());
  const [to, setTo] = useState(localDay());
  const params = useMemo(() => ({ from_d: from, to_d: to }), [from, to]);

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Reports</h2>
        <label className="muted">From{" "}
          <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label className="muted">To{" "}
          <input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        </label>
      </div>

      <div className="tab-row">
        {TABS.map(([key, label]) => (
          <Button
            key={key}
            variant={tab === key ? "primary" : "ghost"}
            size="sm"
            onClick={() => setTab(key)}
          >
            {label}
          </Button>
        ))}
      </div>

      {tab === "summary" && <SummaryTab params={params} money={money} />}
      {tab === "sales" && <SalesTab params={params} money={money} />}
      {tab === "products" && <ProductsTab params={params} money={money} />}
      {tab === "outstanding" && <OutstandingTab money={money} />}
      {tab === "expenses" && <ExpensesTab params={params} money={money} />}
      {tab === "stock" && <StockTab money={money} />}
      {tab === "cashflow" && <CashFlowTab params={params} money={money} />}
      {tab === "custom" && <CustomTab params={params} money={money} />}
    </>
  );
}

/** Money in and out for the period, by kind and by method; and what is owed each way today. */
function CashFlowTab({ params, money }) {
  const { data, loading, error, refetch } = useResource(() => endpoints.cashflow(params), [params]);
  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  return (
    <>
      <p>Net movement: <strong>{money(data.net)}</strong> · Customers owe you {money(data.receivables)} · You owe suppliers {money(data.payables)}</p>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Payment method</th><th>In</th><th>Out and refunds</th><th>Net</th></tr></thead>
          <tbody>{data.methods.map((m) => <tr key={m.method}><td>{METHOD_NAMES[m.method] ?? m.method}</td><td>{money(m.in)}</td><td>{money(m.out)}</td><td>{money(m.net)}</td></tr>)}</tbody>
        </table>
      </div>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Kind</th><th>Amount</th></tr></thead>
          <tbody>{data.kinds.map((k) => <tr key={k.kind}><td>{MOVE_NAMES[k.kind] ?? k.kind}</td><td>{money(k.amount)}</td></tr>)}</tbody>
        </table>
      </div>
    </>
  );
}

function OutstandingTab({ money }) {
  const { data, loading, error, refetch } = useResource(
    () => endpoints.reportOutstanding(), []);
  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  if (!data.items.length) {
    return <EmptyState message="Nothing outstanding — every sale is fully paid. 🎉" />;
  }
  return (
    <div className="card">
      <p>
        <strong>Outstanding: {money(data.total_outstanding)}</strong>{" "}
        <span className="muted">({data.count} unpaid/partial sale(s))</span>
      </p>
      <table className="data-table">
        <thead>
          <tr><th>Receipt</th><th>Date</th><th>Customer</th><th>Total</th><th>Paid</th><th>Balance</th></tr>
        </thead>
        <tbody>
          {data.items.map((row) => (
            <tr key={row.id}>
              <td>{row.receipt_no}</td>
              <td>{row.created_at?.slice(0, 10)}</td>
              <td>{row.customer_name || "Walk-in"}</td>
              <td>{money(row.total)}</td>
              <td>{money(row.paid)}</td>
              <td><strong>{money(row.balance)}</strong></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SummaryTab({ params, money }) {
  const { data, loading, error, refetch } = useResource(
    () => endpoints.reportSummary(params), [params]);
  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  const rows = [
    ["Orders", data.orders],
    ["Revenue", money(data.revenue)],
    ["Tax collected", money(data.tax)],
    ["Discounts given", money(data.discount)],
    ["Cost of goods sold", money(data.cost_of_goods)],
    ["Gross profit", money(data.gross_profit)],
    ["Other income", money(data.other_income ?? 0)],
    ["Expenses", money(data.expenses)],
  ];
  return (
    <div className="card">
      <table className="data-table">
        <tbody>
          {rows.map(([label, value]) => (
            <tr key={label}><td>{label}</td><td>{value}</td></tr>
          ))}
          <tr>
            <td><strong>Net profit</strong></td>
            <td><strong>{money(data.net_profit)}</strong></td>
          </tr>
        </tbody>
      </table>
      <p className="muted">
        Net profit = gross profit + other income − expenses, for {data.from} → {data.to}.
      </p>
    </div>
  );
}

function SalesTab({ params, money }) {
  const [group, setGroup] = useState("day");
  const { data, loading, error, refetch } = useResource(
    () => endpoints.reportSales({ ...params, group }), [params, group]);
  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  if (!data.items.length) return <EmptyState message="No sales in this period." />;
  return (
    <div className="card">
      <p>
        Group by{" "}
        <select value={group} onChange={(e) => setGroup(e.target.value)}>
          <option value="day">Day</option>
          <option value="month">Month</option>
        </select>
      </p>
      <table className="data-table">
        <thead>
          <tr><th>Period</th><th>Orders</th><th>Revenue</th><th>Tax</th><th>Discounts</th></tr>
        </thead>
        <tbody>
          {data.items.map((row) => (
            <tr key={row.period}>
              <td>{row.period}</td>
              <td>{row.orders}</td>
              <td>{money(row.revenue)}</td>
              <td>{money(row.tax)}</td>
              <td>{money(row.discount)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ProductsTab({ params, money }) {
  const [sort, setSort] = useState("revenue");
  const { data, loading, error, refetch } = useResource(
    () => endpoints.reportByProduct({ ...params, sort }), [params, sort]);
  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  if (!data.items.length) return <EmptyState message="No product sales in this period." />;
  return (
    <div className="card">
      <div className="field-group">
        <label htmlFor="product-sort">Rank by</label>
        <select id="product-sort" value={sort} onChange={(event) => setSort(event.target.value)}>
          <option value="revenue">Revenue</option>
          <option value="qty">Quantity sold</option>
          <option value="profit">Profit</option>
        </select>
      </div>
      <table className="data-table">
        <thead>
          <tr><th>Product</th><th>Qty sold</th><th>Revenue</th><th>Cost</th><th>Profit</th></tr>
        </thead>
        <tbody>
          {data.items.map((row) => (
            <tr key={`${row.id}-${row.name}`}>
              <td>{row.name || `#${row.id}`}</td>
              <td>{row.qty}</td>
              <td>{money(row.revenue)}</td>
              <td>{money(row.cost)}</td>
              <td>{money(row.profit)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ExpensesTab({ params, money }) {
  const { data, loading, error, refetch } = useResource(
    () => endpoints.reportExpenses(params), [params]);
  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  return (
    <div className="card">
      <p>
        <strong>Total: {money(data.total)}</strong>{" "}
        <span className="muted">({data.count} entries)</span>
      </p>
      {data.items.length === 0 ? (
        <EmptyState message="No expenses in this period." />
      ) : (
        <table className="data-table">
          <thead><tr><th>Category</th><th>Entries</th><th>Total</th></tr></thead>
          <tbody>
            {data.items.map((row) => (
              <tr key={row.category}>
                <td>{row.category}</td>
                <td>{row.c}</td>
                <td>{money(row.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function StockTab({ money }) {
  const { data, loading, error, refetch } = useResource(() => endpoints.reportStock(), []);
  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  return (
    <div className="card">
      <p>
        <strong>Stock value: {money(data.total_value)}</strong>{" "}
        <span className="muted">({data.low_count} low-stock product(s))</span>
      </p>
      <table className="data-table">
        <thead>
          <tr><th>Product</th><th>Stock</th><th>Min</th><th>Value</th><th /></tr>
        </thead>
        <tbody>
          {data.items.map((row) => (
            <tr key={row.id}>
              <td>{row.name}</td>
              <td>{row.stock_qty}</td>
              <td>{row.min_stock}</td>
              <td>{money(row.stock_value)}</td>
              <td>{row.low ? <span className="tag">low</span> : null}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const NON_GROUPABLE = new Set(["autonumber", "calculated", "image", "file", "long_text"]);

function CustomTab({ params, money }) {
  const { data: registry } = useResource(() => endpoints.listTables(), []);
  const tables = registry?.tables ?? [];
  const [tname, setTname] = useState("");
  const [group, setGroup] = useState("");
  const active = tname || tables[0]?.tname || "";

  const { data: meta } = useResource(
    () => (active ? endpoints.getTableByName(active) : null), [active]);
  const groupable = (meta?.fields ?? []).filter((f) => !NON_GROUPABLE.has(f.ftype));

  const { data, loading, error, refetch } = useResource(
    () => (active ? endpoints.reportCustom(active, { ...params, group }) : null),
    [active, params, group]);

  if (!tables.length) {
    return <EmptyState message="Create a list in the Business Builder first." />;
  }
  if (loading || !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  return (
    <>
      <div className="card">
        <label>List{" "}
          <select value={active}
                  onChange={(e) => { setTname(e.target.value); setGroup(""); }}>
            {tables.map((t) => (
              <option key={t.tname} value={t.tname}>{t.name}</option>
            ))}
          </select>
        </label>{" "}
        <label>Group by{" "}
          <select value={group} onChange={(e) => setGroup(e.target.value)}>
            <option value="">(nothing)</option>
            {groupable.map((f) => (
              <option key={f.col_name} value={f.col_name}>{f.name}</option>
            ))}
          </select>
        </label>
      </div>
      {data.items.length === 0 ? (
        <EmptyState message="No records in this period." />
      ) : (
        <div className="card">
          <table className="data-table">
            <thead>
              <tr>
                <th>{data.grouped_by ?? "All records"}</th>
                <th>Count</th>
                {(data.numeric_fields ?? []).map((f) => (
                  <th key={f.col}>{f.name} (sum)</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.items.map((row, i) => (
                <tr key={i}>
                  <td>{row.group}</td>
                  <td>{row.count}</td>
                  {(data.numeric_fields ?? []).map((f) => (
                    <td key={f.col}>
                      {/cost|price|amount|total/i.test(f.name)
                        ? money(row[`sum_${f.col}`])
                        : row[`sum_${f.col}`]}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
