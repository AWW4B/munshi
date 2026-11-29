import { useState } from "react";
import { endpoints } from "../api/endpoints";
import { useResource, useDebouncedValue } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { useConfirm } from "../context/ConfirmContext";
import { Spinner, ErrorBanner, EmptyState } from "../components/ui/Feedback";
import { Modal } from "../components/ui/Modal";
import { Button } from "../components/ui/Button";
import { MethodSelect, METHOD_NAMES } from "../components/ui/MethodSelect";
import { formatDateTime } from "../lib/format";

/** Money that came in without a sale, kept apart from sales revenue. */
export default function IncomePage() {
  const { money } = useSettings();
  const { user } = useAuth();
  const toast = useToast();
  const confirm = useConfirm();
  const owner = ["owner", "superadmin"].includes(user?.role);
  const [adding, setAdding] = useState(false);
  const [filter, setFilter] = useState({ source: "", from_d: "", to_d: "" });
  const [page, setPage] = useState(1);
  const source = useDebouncedValue(filter.source.trim(), 250);
  const { data, loading, error, refetch } = useResource(
    () => endpoints.income({ ...filter, source, page, page_size: 25 }),
    [source, filter.from_d, filter.to_d, page],
  );
  const narrow = (key) => (event) => { setPage(1); setFilter((f) => ({ ...f, [key]: event.target.value })); };

  const reverse = async (entry) => {
    if (!(await confirm({
      title: "Reverse this income?",
      message: `${entry.source}, ${money(entry.amount)}. An opposite entry is added; the original stays on record.`,
      confirmLabel: "Reverse", danger: true,
    }))) return;
    try {
      await endpoints.reverseIncome(entry.id);
      refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / 25));

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Other income</h2>
        {owner && <Button onClick={() => setAdding(true)}>+ Add income</Button>}
      </div>
      <div className="filters">
        <label>Source<input type="search" value={filter.source} onChange={narrow("source")} /></label>
        <label>From<input type="date" value={filter.from_d} onChange={narrow("from_d")} /></label>
        <label>To<input type="date" value={filter.to_d} onChange={narrow("to_d")} /></label>
        <strong role="status">Total shown: {money(data?.sum ?? 0)}</strong>
      </div>
      {data.items.length === 0 ? <EmptyState title="No other income" hint="Rent you receive, commission and the like." /> : (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Date</th><th>Source</th><th>Note</th><th>Method</th><th>Amount</th><th /></tr></thead>
            <tbody>
              {data.items.map((entry) => (
                <tr key={entry.id}>
                  <td>{formatDateTime(entry.created_at)}</td>
                  <td>{entry.source}</td>
                  <td>{entry.note}</td>
                  <td>{METHOD_NAMES[entry.method] ?? entry.method}</td>
                  <td>{money(entry.amount)}</td>
                  <td>
                    {entry.reversed ? <span className="tag">reversed</span>
                      : !entry.reverses_id && owner && <Button variant="ghost" size="sm" onClick={() => reverse(entry)}>Reverse</Button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <div className="pager">
          <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Newer</Button>
          <span role="status">Page {page} of {pages}</span>
          <Button variant="ghost" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Older</Button>
        </div>
      )}
      {adding && <IncomeDialog onClose={() => setAdding(false)} onSaved={() => { setAdding(false); toast.success("Saved"); refetch(); }} />}
    </>
  );
}

function IncomeDialog({ onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({ source: "", note: "", amount: "" });
  const [method, setMethod] = useState("cash");
  const [saving, setSaving] = useState(false);
  const [key] = useState(() => crypto.randomUUID());
  const set = (field) => (event) => setForm((f) => ({ ...f, [field]: event.target.value }));
  const save = async () => {
    setSaving(true);
    try {
      await endpoints.addIncome({ ...form, amount: Number(form.amount), method, idempotency_key: key });
      onSaved();
    } catch (err) {
      toast.error(err.message);
      setSaving(false);
    }
  };
  return (
    <Modal title="Add income" onClose={onClose}>
      <div className="field-group"><label htmlFor="income-source">Source</label><input id="income-source" value={form.source} onChange={set("source")} /></div>
      <div className="field-group"><label htmlFor="income-amount">Amount</label><input id="income-amount" type="number" min="0" step="0.01" value={form.amount} onChange={set("amount")} /></div>
      <div className="field-group"><label htmlFor="income-method">Received by</label><MethodSelect id="income-method" value={method} onChange={setMethod} /></div>
      <div className="field-group"><label htmlFor="income-note">Note</label><input id="income-note" value={form.note} onChange={set("note")} /></div>
      <div className="modal-actions"><Button loading={saving} onClick={save}>Save</Button></div>
    </Modal>
  );
}
