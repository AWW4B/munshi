import { useState } from "react";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { useToast } from "../context/ToastContext";
import { Spinner, ErrorBanner } from "../components/ui/Feedback";
import { Modal } from "../components/ui/Modal";
import { Button } from "../components/ui/Button";
import { formatDateTime } from "../lib/format";

export default function ExpensesPage() {
  const { money } = useSettings();
  const toast = useToast();
  const [dialogOpen, setDialogOpen] = useState(false);
  const { data, loading, error, refetch } = useResource(
    (signal) => endpoints.listExpenses({ page_size: 50 }, { signal }),
    [],
  );

  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Expenses</h2>
        <Button onClick={() => setDialogOpen(true)}>+ Add expense</Button>
      </div>
      <table className="data-table">
        <thead>
          <tr><th>Date</th><th>Category</th><th>Note</th><th>Amount</th></tr>
        </thead>
        <tbody>
          {(data?.items ?? []).map((expense) => (
            <tr key={expense.id}>
              <td>{formatDateTime(expense.created_at)}</td>
              <td>{expense.category}</td>
              <td>{expense.note || ""}</td>
              <td>{money(expense.amount)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {dialogOpen && (
        <ExpenseDialog
          onClose={() => setDialogOpen(false)}
          onSaved={() => {
            setDialogOpen(false);
            toast.success("Saved");
            refetch();
          }}
        />
      )}
    </>
  );
}

function ExpenseDialog({ onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({ category: "", note: "", amount: "" });
  const [saving, setSaving] = useState(false);
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  const save = async () => {
    setSaving(true);
    try {
      await endpoints.createExpense({
        category: form.category,
        note: form.note,
        amount: Number(form.amount),
      });
      onSaved();
    } catch (err) {
      toast.error(err.message);
      setSaving(false);
    }
  };

  return (
    <Modal title="Add expense" onClose={onClose}>
      <div className="field-group">
        <label>Category</label>
        <input placeholder="Rent, Salary, Utilities…" value={form.category} onChange={set("category")} />
      </div>
      <div className="field-group">
        <label>Note</label>
        <input value={form.note} onChange={set("note")} />
      </div>
      <div className="field-group">
        <label>Amount</label>
        <input type="number" step="0.01" value={form.amount} onChange={set("amount")} />
      </div>
      <div className="modal-actions">
        <Button loading={saving} onClick={save}>Save</Button>
      </div>
    </Modal>
  );
}
