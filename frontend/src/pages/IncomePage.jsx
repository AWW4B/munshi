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
import { RangeChips, rangeDates } from "../components/ui/RangeChips";
import { RowMenu } from "../components/ui/RowMenu";

/** Money that came in without a sale, kept apart from sales revenue. */
export default function IncomePage() {
  const { money } = useSettings();
  const { user } = useAuth();
  const toast = useToast();
  const confirm = useConfirm();
  const owner = ["owner", "superadmin"].includes(user?.role);
  const [adding, setAdding] = useState(false);
  const [filter, setFilter] = useState(() => {
    const [from_d, to_d] = rangeDates("month");
    return { source: "", range: "month", from_d, to_d };
  });
  const [page, setPage] = useState(1);
  const source = useDebouncedValue(filter.source.trim(), 250);
  const { data, loading, error, refetch } = useResource(
    () => endpoints.income({ source, from_d: filter.from_d, to_d: filter.to_d, page, page_size: 25 }),
    [source, filter.from_d, filter.to_d, page],
  );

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
        <h2 className="grow">{filter.range === "month" ? "Other income this month" : "Other income"} {money(data?.sum ?? 0)}</h2>
        {owner && <Button onClick={() => setAdding(true)}>Add income</Button>}
      </div>
      <div className="range">
        <label>Source<input type="search" value={filter.source}
          onChange={(e) => { setPage(1); setFilter((f) => ({ ...f, source: e.target.value })); }} /></label>
        <RangeChips options={["today", "week", "month", "all", "custom"]} value={filter.range}
          from={filter.from_d} to={filter.to_d}
          onChange={(range, from_d, to_d) => { setPage(1); setFilter((f) => ({ ...f, range, from_d, to_d })); }} />
      </div>
      {data.items.length === 0 ? <EmptyState title="No other income" hint="Rent you receive, commission and the like." /> : (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Source</th><th>Date</th><th>Note</th><th>Method</th><th className="num">Amount</th><th aria-label="Actions" /></tr></thead>
            <tbody>
              {data.items.map((entry) => (
                <tr key={entry.id}>
                  <td>{entry.source}{entry.reversed ? <span className="cell-sub">Reversed</span> : null}</td>
                  <td>{formatDateTime(entry.created_at)}</td>
                  <td>{entry.note}</td>
                  <td>{METHOD_NAMES[entry.method] ?? entry.method}</td>
                  <td className="num">{money(entry.amount)}</td>
                  <td className="num">
                    {!entry.reversed && !entry.reverses_id && owner && (
                      <RowMenu label={`More for ${entry.source}`}>
                        <button type="button" className="bad-text" onClick={() => reverse(entry)}>Reverse</button>
                      </RowMenu>
                    )}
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
