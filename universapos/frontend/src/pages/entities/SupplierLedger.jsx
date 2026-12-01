import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useSettings } from "../../context/SettingsContext";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { MethodSelect } from "../../components/ui/MethodSelect";
import { formatDateTime } from "../../lib/format";

const KINDS = { purchase: "Bought on credit", payment: "Paid", return: "Goods returned" };

/** What the shop owes one supplier, every entry with the balance after it. */
export function SupplierLedger({ supplierId, onClose, onChanged, onEdit }) {
  const { money } = useSettings();
  const { user } = useAuth();
  const toast = useToast();
  const { data, loading, error, refetch } = useResource(() => endpoints.supplierLedger(supplierId), [supplierId]);
  const [amount, setAmount] = useState("");
  const [reference, setReference] = useState("");
  const [method, setMethod] = useState("cash");
  const [saving, setSaving] = useState(false);
  const [key, setKey] = useState(() => crypto.randomUUID());
  const owner = ["owner", "superadmin"].includes(user?.role);
  const owed = data?.supplier.balance ?? 0;

  const pay = async (event) => {
    event.preventDefault();
    setSaving(true);
    try {
      await endpoints.paySupplier(supplierId, { amount: Number(amount), method, reference, idempotency_key: key });
      toast.success("Payment recorded");
      setAmount("");
      setReference("");
      setKey(crypto.randomUUID());
      await refetch();
      onChanged?.();
    } catch (err) {
      toast.error(err.message);
    }
    setSaving(false);
  };

  return (
    <Modal title={data ? `${data.supplier.name}: you owe ${money(owed)}` : "Supplier"} onClose={onClose}>
      {loading && !data ? <Spinner /> : error ? <ErrorBanner error={error} onRetry={refetch} /> : (
        <>
          {owner && owed > 0 && (
            <form className="filters" onSubmit={pay}>
              <label>Amount to pay<input type="number" step="0.01" min="0" aria-label="Amount to pay" value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
              <label>Method<MethodSelect value={method} onChange={setMethod} /></label>
              <label>Reference<input value={reference} onChange={(e) => setReference(e.target.value)} /></label>
              <Button type="submit" loading={saving}>Pay supplier</Button>
            </form>
          )}
          {data.entries.length === 0 ? <EmptyState title="Nothing owed or paid yet" /> : (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Date</th><th>Entry</th><th>Reference</th><th className="num">Amount</th><th className="num">Owed after</th></tr></thead>
                <tbody>
                  {data.entries.map((entry) => (
                    <tr key={entry.id}>
                      <td>{formatDateTime(entry.created_at)}</td>
                      <td>{KINDS[entry.entry_type] ?? entry.entry_type}{entry.method ? ` (${entry.method})` : ""}</td>
                      <td>{entry.note}</td>
                      <td className="num">{money(entry.amount)}</td>
                      <td className="num">{money(entry.balance)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {onEdit && (
            <div className="modal-actions">
              <Button variant="ghost" onClick={onEdit}>Edit</Button>
            </div>
          )}
        </>
      )}
    </Modal>
  );
}
