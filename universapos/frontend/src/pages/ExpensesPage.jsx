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
import { MethodSelect } from "../components/ui/MethodSelect";
import { formatDateTime } from "../lib/format";

export default function ExpensesPage() {
  const { money } = useSettings();
  const { user } = useAuth();
  const toast = useToast();
  const confirm = useConfirm();
  const mayCorrect = ["owner", "manager", "superadmin"].includes(user?.role);
  const [dialog, setDialog] = useState(null); // {} for a new entry, the entry being corrected otherwise
  const [filter, setFilter] = useState({ category: "", date_from: "", date_to: "" });
  const [page, setPage] = useState(1);
  const category = useDebouncedValue(filter.category.trim(), 250);
  const { data, loading, error, refetch } = useResource(
    (signal) => endpoints.listExpenses({ ...filter, category, page, page_size: 25 }, { signal }),
    [category, filter.date_from, filter.date_to, page],
  );
  const narrow = (key) => (event) => { setPage(1); setFilter((f) => ({ ...f, [key]: event.target.value })); };

  const reverse = async (expense) => {
    if (!(await confirm({
      title: "Reverse this expense?",
      message: `${expense.category}, ${money(expense.amount)}. An opposite entry is added; the original stays on record.`,
      confirmLabel: "Reverse",
      danger: true,
    }))) return;
    try {
      await endpoints.reverseExpense(expense.id);
      toast.success("Reversed");
      refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  const items = data?.items ?? [];
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / 25));

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Expenses</h2>
        <Button onClick={() => setDialog({})}>+ Add expense</Button>
      </div>
      <div className="filters">
        <label>Category<input type="search" value={filter.category} onChange={narrow("category")} /></label>
        <label>From<input type="date" value={filter.date_from} onChange={narrow("date_from")} /></label>
        <label>To<input type="date" value={filter.date_to} onChange={narrow("date_to")} /></label>
        <strong role="status">Total shown: {money(data?.sum ?? 0)}</strong>
      </div>
      {items.length === 0 ? (
        <EmptyState title="No expenses" hint="Nothing matches, or nothing was recorded yet." />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Date</th><th>Category</th><th>Note</th><th>By</th><th>Amount</th><th /></tr>
            </thead>
            <tbody>
              {items.map((expense) => (
                <tr key={expense.id}>
                  <td>{formatDateTime(expense.created_at)}</td>
                  <td>{expense.category}</td>
                  <td>{expense.note || ""}</td>
                  <td>{expense.user_name || ""}</td>
                  <td>{money(expense.amount)}</td>
                  <td>
                    <div className="table-actions">
                    {expense.reversed ? <span className="tag">reversed</span>
                      : !expense.reverses_id && mayCorrect && (
                        <>
                          <Button variant="ghost" size="sm" onClick={() => setDialog(expense)}>Correct</Button>
                          <Button variant="ghost" size="sm" onClick={() => reverse(expense)}>Reverse</Button>
                        </>
                      )}
                    </div>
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

      {dialog && (
        <ExpenseDialog
          original={dialog.id ? dialog : null}
          onClose={() => setDialog(null)}
          onSaved={() => {
            setDialog(null);
            toast.success("Saved");
            refetch();
          }}
        />
      )}
    </>
  );
}

function ExpenseDialog({ original, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({
    category: original?.category ?? "", note: original?.note ?? "", amount: original?.amount ?? "",
  });
  const [method, setMethod] = useState(original?.method || "cash");
  const [saving, setSaving] = useState(false);
  const [key] = useState(() => crypto.randomUUID()); // one entry per dialog
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  const save = async () => {
    setSaving(true);
    const entry = { category: form.category, note: form.note, amount: Number(form.amount), method };
    try {
      if (original) await endpoints.reverseExpense(original.id, entry);
      else await endpoints.createExpense({ ...entry, idempotency_key: key });
      onSaved();
    } catch (err) {
      toast.error(err.message);
      setSaving(false);
    }
  };

  return (
    <Modal title={original ? "Correct expense" : "Add expense"} onClose={onClose}>
      <div className="field-group">
        <label htmlFor="expense-category">Category</label>
        <input id="expense-category" value={form.category} onChange={set("category")} />
      </div>
      <div className="field-group">
        <label htmlFor="expense-note">Note</label>
        <input id="expense-note" value={form.note} onChange={set("note")} />
      </div>
      <div className="field-group">
        <label htmlFor="expense-amount">Amount</label>
        <input id="expense-amount" type="number" min="0" step="0.01" value={form.amount} onChange={set("amount")} />
      </div>
      <div className="field-group">
        <label htmlFor="expense-method">Paid by</label>
        <MethodSelect id="expense-method" value={method} onChange={setMethod} />
      </div>
      {original && <p className="muted">The old entry is reversed and this one replaces it, on the same date.</p>}
      <div className="modal-actions">
        <Button loading={saving} onClick={save}>Save</Button>
      </div>
    </Modal>
  );
}
