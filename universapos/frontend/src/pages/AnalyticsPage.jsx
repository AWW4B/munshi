import { useState } from "react";
import { Link } from "react-router-dom";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { useToast } from "../context/ToastContext";
import { Spinner, ErrorBanner, EmptyState } from "../components/ui/Feedback";
import { Modal } from "../components/ui/Modal";
import { Button } from "../components/ui/Button";
import { localDay } from "../lib/format";

const TABS = [["restock", "Restock"], ["forecast", "Forecast"], ["margins", "Margins"], ["rules", "Rules"]];

/** Estimates worked out on this computer from the shop's own records. Advice only. */
export default function AnalyticsPage() {
  const [tab, setTab] = useState("restock");
  return (
    <>
      <div className="page-head"><h2 className="grow">Analytics</h2></div>
      <p className="muted">Estimates from your own records, worked out on this computer. Nothing is ordered or changed for you.</p>
      <div className="segmented" role="group" aria-label="Analytics view">
        {TABS.map(([key, label]) => <button key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</button>)}
      </div>
      {tab === "restock" && <Restock />}
      {tab === "forecast" && <Forecast />}
      {tab === "margins" && <Margins />}
      {tab === "rules" && <Rules />}
    </>
  );
}

function Table({ head, children }) {
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

function useData(load, deps) {
  const state = useResource(load, deps);
  const waiting = state.loading ? <Spinner label="Working it out…" /> : state.error ? <ErrorBanner error={state.error} onRetry={state.refetch} /> : null;
  return { ...state, waiting };
}

function Restock() {
  const { data, waiting } = useData(() => endpoints.restock(), []);
  if (waiting) return waiting;
  if (!data.items.length) return <EmptyState title="Nothing needs reordering" hint="Products without enough sales history need a low-stock level to be listed." />;
  return (
    <>
      <Table head={["Product", "In stock", "On order", "Sells a day", "Delivery days", "Reorder at", "Suggested order", "Basis"]}>
        {data.items.map((r) => (
          <tr key={r.id}>
            <td>{r.name}</td><td>{r.stock}</td><td>{r.on_order}</td><td>{r.daily ?? "—"}</td><td>{r.lead_days}</td>
            <td>{r.reorder_point}</td><td><strong>{r.suggest}</strong></td>
            <td>{r.basis === "forecast" ? `Forecast: ${r.cover_days} days of cover, ${r.safety_days} spare`
              : <span title={r.reason}>Rule only: twice the low-stock level (not enough history)</span>}</td>
          </tr>
        ))}
      </Table>
      <p><Link to="/orders">Make a purchase order</Link></p>
    </>
  );
}

function Forecast() {
  const { data, waiting } = useData(() => endpoints.forecast(), []);
  const [open, setOpen] = useState(null);
  if (waiting) return waiting;
  if (!data.items.length) return <EmptyState title="No products yet" />;
  return (
    <>
      <p className="muted">From {data.from}. "Off by" is how far the method missed when tried on the last 14 days.</p>
      <Table head={["Product", "Next 7 days", "Next 30 days", "Method", "Off by", "History used", ""]}>
        {data.items.map((r) => (
          <tr key={r.id}>
            <td>{r.name}</td>
            <td>{r.next7 ?? "—"}</td><td>{r.next30 ?? "—"}</td>
            <td>{r.method}{r.limited && <> <span className="tag tag--danger" title={r.reason}>limited</span><div className="muted">{r.reason}</div></>}</td>
            <td>{r.error == null ? "—" : `${r.error}%`}</td>
            <td>{r.days_of_history ? `${r.from} to ${r.to} (${r.days_with_sales} selling days of ${r.days_of_history})` : "None"}</td>
            <td><Button variant="ghost" size="sm" aria-label={`Past forecasts for ${r.name}`} onClick={() => setOpen(r)}>Compare</Button></td>
          </tr>
        ))}
      </Table>
      {open && <Past product={open} onClose={() => setOpen(null)} />}
    </>
  );
}

function Past({ product, onClose }) {
  const { data, waiting } = useData(() => endpoints.forecastHistory(product.id), [product.id]);
  return (
    <Modal title={`${product.name}: forecast and actual`} onClose={onClose}>
      {waiting || (data.items.length === 0 ? <EmptyState title="No earlier forecast yet" hint="Each day you open Analytics, that day's forecast is kept for comparing." /> : (
        <Table head={["Week", "Expected", "Sold"]}>
          {data.items.map((r) => (
            <tr key={r.from}><td>{r.from} to {r.to}{r.finished ? "" : " (not over)"}</td><td>{r.expected ?? "—"}</td><td>{r.actual}</td></tr>
          ))}
        </Table>
      ))}
    </Modal>
  );
}

function Margins() {
  const { money } = useSettings();
  const ago = new Date();
  ago.setDate(ago.getDate() - 29);
  const [filter, setFilter] = useState({ from_d: localDay(ago), to_d: localDay(new Date()), category_id: "" });
  const [flagged, setFlagged] = useState(false);
  const categories = useResource(() => endpoints.listCategories({ page_size: 200 }), []);
  const { data, waiting } = useData(() => endpoints.margins(filter), [filter.from_d, filter.to_d, filter.category_id]);
  const set = (key) => (event) => setFilter((f) => ({ ...f, [key]: event.target.value }));
  const pct = (v) => (v == null ? "—" : `${v}%`);
  const rows = (data?.items ?? []).filter((r) => !flagged || r.flags.length);
  return (
    <>
      <div className="filters">
        <label>From<input type="date" value={filter.from_d} onChange={set("from_d")} /></label>
        <label>To<input type="date" value={filter.to_d} onChange={set("to_d")} /></label>
        <label>Category
          <select value={filter.category_id} onChange={set("category_id")}>
            <option value="">All</option>
            {(categories.data?.items ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </label>
        <label className="check-row"><input type="checkbox" checked={flagged} onChange={(e) => setFlagged(e.target.checked)} /> Only flagged</label>
      </div>
      {waiting || (
        <>
          <p className="muted">Cost is the weighted average of what you paid. "Earlier" is {data.previous_from} to {data.previous_to}. Low means under {data.low_margin}%.</p>
          {rows.length === 0 ? <EmptyState title="Nothing to show" /> : (
            <Table head={["Product", "Average cost", "Price", "Margin now", "Sales in period", "Profit in period", "Margin in period", "Earlier", "Flags"]}>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>{r.name}</td><td>{money(r.cost)}</td><td>{money(r.price)}</td><td>{pct(r.margin)}</td><td>{money(r.revenue)}</td>
                  <td>{money(r.profit)}</td><td>{pct(r.period_margin)}</td><td>{pct(r.previous_margin)}</td>
                  <td>{r.flags.map((f) => <span key={f} className={`tag ${f === "margin rose" ? "tag--ok" : "tag--danger"}`}>{f}</span>)}</td>
                </tr>
              ))}
            </Table>
          )}
        </>
      )}
    </>
  );
}

const FIELDS = [["lead_days", "Delivery takes (days)"], ["safety_days", "Spare stock (days of sales)"], ["cover_days", "Order enough for (days)"],
  ["min_weeks", "History needed for a forecast (weeks)"], ["low_margin", "Low margin is under (%)"]];

function Rules() {
  const toast = useToast();
  const { data, waiting, refetch } = useData(() => endpoints.analyticsSettings(), []);
  const products = useResource(() => endpoints.listEntity("products", { page_size: 200 }), []);
  const [form, setForm] = useState({});
  const [one, setOne] = useState({ product_id: "", product_lead: "" });
  const save = async (body) => {
    try {
      await endpoints.saveAnalyticsSettings(body);
      toast.success("Saved");
      setForm({});
      refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };
  if (waiting) return waiting;
  return (
    <div className="card">
      {FIELDS.map(([key, label]) => (
        <div className="field-group" key={key}>
          <label htmlFor={key}>{label}</label>
          <input id={key} type="number" min="0" value={form[key] ?? data[key]} onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))} />
        </div>
      ))}
      <Button onClick={() => save(form)}>Save rules</Button>
      <h3>Delivery time for one product</h3>
      <div className="filters">
        <label>Product
          <select aria-label="Product with its own delivery time" value={one.product_id} onChange={(e) => setOne({ product_id: e.target.value, product_lead: data.lead[e.target.value] ?? "" })}>
            <option value="" />
            {(products.data?.items ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}{data.lead[p.id] != null ? ` (${data.lead[p.id]} days)` : ""}</option>)}
          </select>
        </label>
        <label>Days (empty uses the shop's)<input type="number" min="0" value={one.product_lead} onChange={(e) => setOne((o) => ({ ...o, product_lead: e.target.value }))} /></label>
        <Button variant="ghost" disabled={!one.product_id} onClick={() => save({ product_id: Number(one.product_id), product_lead: one.product_lead })}>Save for product</Button>
      </div>
    </div>
  );
}
