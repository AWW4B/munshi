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
import { formatDateTime, localDay } from "../lib/format";
import { RangeChips, rangeDates } from "../components/ui/RangeChips";
import { RowMenu } from "../components/ui/RowMenu";
import { Bars } from "../components/ui/Bars";

/** First and last day of the month before this one. */
const lastMonth = () => {
  const today = new Date();
  return { date_from: localDay(new Date(today.getFullYear(), today.getMonth() - 1, 1)),
    date_to: localDay(new Date(today.getFullYear(), today.getMonth(), 0)) };
};

export default function ExpensesPage() {
  const { money } = useSettings();
  const { user } = useAuth();
  const toast = useToast();
  const confirm = useConfirm();
  const mayCorrect = ["owner", "manager", "superadmin"].includes(user?.role);
  const [dialog, setDialog] = useState(null); // {} for a new entry, the entry being corrected otherwise
  const [filter, setFilter] = useState(() => {
    const [date_from, date_to] = rangeDates("month");
    return { category: "", range: "month", date_from, date_to };
  });
  const [page, setPage] = useState(1);
  const category = useDebouncedValue(filter.category.trim(), 250);
  const { data, loading, error, refetch } = useResource(
    (signal) => endpoints.listExpenses(
      { category, date_from: filter.date_from, date_to: filter.date_to, page, page_size: 25 }, { signal }),
    [category, filter.date_from, filter.date_to, page],
  );
  const before = useResource(() => endpoints.listExpenses({ ...lastMonth(), page_size: 1 }), [data?.sum]);
  // the breakdown covers every entry in the dates, not only this page
  const byCategory = useResource(
    () => endpoints.reportExpenses({ from_d: filter.date_from, to_d: filter.date_to }),
    [filter.date_from, filter.date_to, data?.sum], { enabled: mayCorrect });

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
        <div className="grow">
          <h2>{filter.range === "month" ? "Expenses this month" : "Expenses"} {money(data?.sum ?? 0)}</h2>
          <div className="page-head__sub">
            {before.data?.total ? `Last month ${money(before.data.sum)}` : "No earlier month yet"}
            {user?.role === "cashier" ? " · entries you made" : ""}
          </div>
        </div>
        <Button onClick={() => setDialog({})}>Add expense</Button>
      </div>
      <div className="range">
        <label>Category<input type="search" value={filter.category}
          onChange={(e) => { setPage(1); setFilter((f) => ({ ...f, category: e.target.value })); }} /></label>
        <RangeChips options={["today", "week", "month", "all", "custom"]} value={filter.range}
          from={filter.date_from} to={filter.date_to}
          onChange={(range, date_from, date_to) => { setPage(1); setFilter((f) => ({ ...f, range, date_from, date_to })); }} />
      </div>
      {!category && byCategory.data?.items?.length > 1 && (
        <Bars label="Expenses by category" items={byCategory.data.items.map((row) => (
          { name: row.category, value: row.total, text: money(row.total) }))} />
      )}
      {items.length === 0 ? (
        <EmptyState title="No expenses" hint="Nothing matches, or nothing was recorded in these dates." />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Category</th><th>Date</th><th>Note</th><th>By</th><th className="num">Amount</th><th aria-label="Actions" /></tr>
            </thead>
            <tbody>
              {items.map((expense) => (
                <tr key={expense.id}>
                  <td>{expense.category}{expense.reversed ? <span className="cell-sub">Reversed</span> : null}</td>
                  <td>{formatDateTime(expense.created_at)}</td>
                  <td>{expense.note || ""}</td>
                  <td>{expense.user_name || ""}</td>
                  <td className="num">{money(expense.amount)}</td>
                  <td className="num">
                    {!expense.reversed && !expense.reverses_id && mayCorrect && (
                      <RowMenu label={`More for ${expense.category}`}>
                        <button type="button" onClick={() => setDialog(expense)}>Correct</button>
                        <button type="button" className="bad-text" onClick={() => reverse(expense)}>Reverse</button>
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
