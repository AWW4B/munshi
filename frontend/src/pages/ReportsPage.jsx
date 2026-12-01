import { useMemo, useState } from "react";
import { endpoints } from "../api/endpoints";
import { METHOD_NAMES, MOVE_NAMES } from "../components/ui/MethodSelect";
import { useResource } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { Spinner, ErrorBanner, EmptyState } from "../components/ui/Feedback";
import { Bars } from "../components/ui/Bars";
import { RangeChips, rangeDates } from "../components/ui/RangeChips";
import { count, formatDay, localDay } from "../lib/format";

const GROUPS = [
  ["Money", [["summary", "Summary"], ["sales", "Sales"], ["cashflow", "Cash flow"], ["expenses", "Expenses"],
    ["outstanding", "Who owes you"]]],
  ["Goods", [["products", "Top products"], ["stock", "Stock value"]]],
  ["Yours", [["custom", "Custom lists"]]],
];
// these two describe today, so they take no dates
const NOW = new Set(["outstanding", "stock"]);

const day = (text) => new Date(`${text}T00:00:00`);

/** The period of the same length just before this one. */
function before({ from_d, to_d }) {
  if (!from_d || !to_d) return null;
  const length = Math.round((day(to_d) - day(from_d)) / 864e5) + 1;
  const end = day(from_d);
  end.setDate(end.getDate() - 1);
  const start = new Date(end);
  start.setDate(start.getDate() - length + 1);
  return { from_d: localDay(start), to_d: localDay(end) };
}

/** Reports: how did this period go, compared with the one before? */
export default function ReportsPage() {
  const { money } = useSettings();
  const [tab, setTab] = useState("summary");
  const [period, setPeriod] = useState(() => {
    const [from, to] = rangeDates("days30");
    return { range: "days30", from, to };
  });
  const params = useMemo(() => ({ from_d: period.from, to_d: period.to }), [period.from, period.to]);
  const earlier = useMemo(() => before(params), [params]);
  const title = GROUPS.flatMap(([, list]) => list).find(([key]) => key === tab)[1];
  const props = { params, earlier, money };

  return (
    <div className="side-page">
      <nav className="side-list" aria-label="Reports">
        {GROUPS.map(([group, list]) => (
          <div key={group}>
            <h4>{group}</h4>
            {list.map(([key, label]) => (
              <button key={key} type="button" aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>
            ))}
          </div>
        ))}
      </nav>
      <div className="side-page__body">
        <h2>{title}</h2>
        {NOW.has(tab) ? <p className="muted">As things stand today.</p> : (
          <RangeChips options={["today", "week", "days30", "month", "custom"]} value={period.range}
            from={period.from} to={period.to} onChange={(range, from, to) => setPeriod({ range, from, to })} />
        )}
        {tab === "summary" && <SummaryTab {...props} />}
        {tab === "sales" && <SalesTab {...props} />}
        {tab === "products" && <ProductsTab {...props} />}
        {tab === "outstanding" && <OutstandingTab money={money} />}
        {tab === "expenses" && <ExpensesTab {...props} />}
        {tab === "stock" && <StockTab money={money} />}
        {tab === "cashflow" && <CashFlowTab {...props} />}
        {tab === "custom" && <CustomTab {...props} />}
      </div>
    </div>
  );
}

/** A report and, when the earlier period has records, the same report for it. */
function useCompared(load, params, earlier, deps = []) {
  const now = useResource(() => load(params), [params, ...deps]);
  const then = useResource(() => load(earlier), [earlier, ...deps], { enabled: Boolean(earlier) });
  return { ...now, before: then.data };
}

const waiting = (state) => (state.loading && !state.data ? <Spinner />
  : state.error ? <ErrorBanner error={state.error} onRetry={state.refetch} /> : null);

/** Money in and out for the period, by method and by kind. */
function CashFlowTab({ params, money }) {
  const state = useResource(() => endpoints.cashflow(params), [params]);
  const { data } = state;
  if (waiting(state)) return waiting(state);
  return (
    <>
      <div className="page-total">Net {data.net < 0 ? "out" : "in"} {money(Math.abs(data.net))}</div>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Payment method</th><th className="num">In</th><th className="num">Out and refunds</th><th className="num">Net</th></tr></thead>
          <tbody>{data.methods.map((m) => <tr key={m.method}><td>{METHOD_NAMES[m.method] ?? m.method}</td><td className="num">{money(m.in)}</td><td className="num">{money(m.out)}</td><td className="num">{money(m.net)}</td></tr>)}</tbody>
        </table>
      </div>
      <dl className="statement">
        {data.kinds.map((k) => <div key={k.kind}><dt>{MOVE_NAMES[k.kind] ?? k.kind}</dt><dd>{money(k.amount)}</dd></div>)}
      </dl>
    </>
  );
}

function OutstandingTab({ money }) {
  const state = useResource(() => endpoints.reportOutstanding(), []);
  const { data } = state;
  if (waiting(state)) return waiting(state);
  if (!data.items.length) return <EmptyState title="Nothing to collect: every bill is paid." />;
  // one line per customer, whoever has waited longest first
  const people = new Map();
  data.items.forEach((row) => {
    const name = row.customer_name || "Walk-in";
    const known = people.get(name) ?? { name, bills: 0, balance: 0, oldest: row.created_at };
    known.bills += 1;
    known.balance += Number(row.balance);
    if (row.created_at < known.oldest) known.oldest = row.created_at;
    people.set(name, known);
  });
  const days = (since) => Math.max(0, Math.round((day(localDay()) - day(since.slice(0, 10))) / 864e5));
  return (
    <>
      <div className="page-total">Customers owe you {money(data.total_outstanding)}</div>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Customer</th><th className="num">Bills</th><th>Oldest bill</th><th className="num">Owes you</th></tr></thead>
          <tbody>
            {[...people.values()].sort((a, b) => a.oldest.localeCompare(b.oldest)).map((person) => (
              <tr key={person.name}>
                <td>{person.name}</td>
                <td className="num">{person.bills}</td>
                <td>{formatDay(person.oldest)} · {days(person.oldest) === 0 ? "today" : count(days(person.oldest), "day")}</td>
                <td className="num">{money(person.balance)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function SummaryTab({ params, earlier, money }) {
  const state = useCompared(endpoints.reportSummary, params, earlier);
  const { data } = state;
  if (waiting(state)) return waiting(state);
  const old = state.before?.orders || state.before?.expenses ? state.before : null;
  const rows = [
    ["Sales", "revenue"], ["Tax collected", "tax", true], ["Discounts given", "discount", true],
    ["Cost of goods sold", "cost_of_goods"], ["Sales profit", "gross_profit"], ["Other income", "other_income"],
    ["Expenses", "expenses"],
  ].filter(([, key, onlyIfAny]) => !onlyIfAny || data[key] || old?.[key]);
  const loss = data.net_profit < 0;
  return (
    <>
      <div className={`page-total${loss ? " money-bad" : ""}`}>
        {loss ? "Net loss" : "Net profit"} {money(Math.abs(data.net_profit))}
      </div>
      <p className="muted">{count(data.orders, "bill")}. Net profit is sales profit plus other income, less expenses.</p>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>{formatDay(params.from_d, true)} to {formatDay(params.to_d, true)}</th><th className="num">This period</th>{old && <th className="num">The one before</th>}</tr></thead>
          <tbody>
            {rows.map(([label, key]) => (
              <tr key={key}><td>{label}</td><td className="num">{money(data[key] ?? 0)}</td>{old && <td className="num">{money(old[key] ?? 0)}</td>}</tr>
            ))}
            <tr>
              <td><strong>{loss ? "Net loss" : "Net profit"}</strong></td>
              <td className="num"><strong>{money(data.net_profit)}</strong></td>
              {old && <td className="num"><strong>{money(old.net_profit)}</strong></td>}
            </tr>
          </tbody>
        </table>
      </div>
      {!old && <p className="muted">No records in the period before, so there is nothing to compare with.</p>}
    </>
  );
}

function SalesTab({ params, earlier, money }) {
  const [group, setGroup] = useState("day");
  const state = useCompared((p) => endpoints.reportSales({ ...p, group }), params, earlier, [group]);
  const { data } = state;
  if (waiting(state)) return waiting(state);
  const total = (items) => (items ?? []).reduce((sum, row) => sum + Number(row.revenue), 0);
  const label = (period) => (period.length === 10 ? formatDay(period, true) : period);
  return (
    <>
      <div className="page-total">Sales {money(total(data.items))}</div>
      <p className="muted">{state.before?.items?.length ? `The period before: ${money(total(state.before.items))}` : "No sales in the period before."}</p>
      <div className="chips" role="group" aria-label="Group by">
        <button type="button" aria-pressed={group === "day"} onClick={() => setGroup("day")}>Per day</button>
        <button type="button" aria-pressed={group === "month"} onClick={() => setGroup("month")}>Per month</button>
      </div>
      {!data.items.length ? <EmptyState title="No sales in this period." /> : (
        <>
          <Bars label="Sales" items={data.items.map((row) => (
            { name: label(row.period), value: row.revenue, text: money(row.revenue), note: count(row.orders, "bill") }))} />
          {data.items.some((row) => row.tax || row.discount) && (
            <dl className="statement">
              <div><dt>Tax collected</dt><dd>{money(data.items.reduce((s, r) => s + Number(r.tax), 0))}</dd></div>
              <div><dt>Discounts given</dt><dd>{money(data.items.reduce((s, r) => s + Number(r.discount), 0))}</dd></div>
            </dl>
          )}
        </>
      )}
    </>
  );
}

function ProductsTab({ params, money }) {
  const [sort, setSort] = useState("revenue");
  const state = useResource(() => endpoints.reportByProduct({ ...params, sort }), [params, sort]);
  const { data } = state;
  if (waiting(state)) return waiting(state);
  const show = (row) => (sort === "qty" ? count(row.qty, "sold", "sold") : money(row[sort]));
  return (
    <>
      <div className="field-group">
        <label htmlFor="product-sort">Rank by</label>
        <select id="product-sort" value={sort} onChange={(event) => setSort(event.target.value)}>
          <option value="revenue">Sales</option>
          <option value="qty">Quantity sold</option>
          <option value="profit">Profit</option>
        </select>
      </div>
      {!data.items.length ? <EmptyState title="No product sales in this period." /> : (
        <>
          <Bars label="Top products" items={data.items.slice(0, 10).map((row) => (
            { name: row.name || `#${row.id}`, value: row[sort], text: show(row) }))} />
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr><th>Product</th><th className="num">Sold</th><th className="num">Sales</th><th className="num">Cost</th><th className="num">Profit</th></tr>
              </thead>
              <tbody>
                {data.items.map((row) => (
                  <tr key={`${row.id}-${row.name}`}>
                    <td>{row.name || `#${row.id}`}</td>
                    <td className="num">{row.qty}</td>
                    <td className="num">{money(row.revenue)}</td>
                    <td className="num">{money(row.cost)}</td>
                    <td className="num">{money(row.profit)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}

function ExpensesTab({ params, earlier, money }) {
  const state = useCompared(endpoints.reportExpenses, params, earlier);
  const { data } = state;
  if (waiting(state)) return waiting(state);
  const old = state.before?.count ? state.before : null;
  const change = (row) => {
    if (!old) return undefined;
    const was = old.items.find((o) => o.category === row.category)?.total ?? 0;
    return row.total === was ? "same as before" : `${money(Math.abs(row.total - was))} ${row.total > was ? "more" : "less"}`;
  };
  return (
    <>
      <div className="page-total">Expenses {money(data.total)}</div>
      <p className="muted">{count(data.count, "entry", "entries")}. {old ? `The period before: ${money(old.total)}` : "No expenses in the period before."}</p>
      {data.items.length === 0 ? <EmptyState title="No expenses in this period." /> : (
        <Bars label="Expenses by category" items={data.items.map((row) => (
          { name: row.category, value: row.total, text: money(row.total), note: change(row) }))} />
      )}
    </>
  );
}

function StockTab({ money }) {
  const state = useResource(() => endpoints.reportStock(), []);
  const { data } = state;
  if (waiting(state)) return waiting(state);
  const items = [...data.items].sort((a, b) => (b.stock_value ?? 0) - (a.stock_value ?? 0));
  const share = (row) => (data.total_value > 0 ? `${Math.round((row.stock_value / data.total_value) * 100)}%` : undefined);
  return (
    <>
      <div className="page-total">Stock cost {money(data.total_value)}</div>
      <p className="muted">{count(data.low_count, "product")} low or out.</p>
      {!items.length ? <EmptyState title="No products yet." /> : (
        <Bars label="Where the money is" items={items.map((row) => (
          { name: row.name, value: row.stock_value ?? 0, text: money(row.stock_value), note: share(row) }))} />
      )}
    </>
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
    return <EmptyState title="Create a list first, under Settings, Lists." />;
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
        <EmptyState title="No records in this period." />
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
