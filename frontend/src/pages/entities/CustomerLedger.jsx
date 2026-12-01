import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useSettings } from "../../context/SettingsContext";
import { useToast } from "../../context/ToastContext";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { MethodSelect } from "../../components/ui/MethodSelect";
import { SendWhatsApp } from "../../components/ui/SendWhatsApp";
import { useAuth } from "../../context/AuthContext";
import { Spinner, ErrorBanner } from "../../components/ui/Feedback";
import { formatDateTime } from "../../lib/format";
import { saleState } from "../../lib/status";

const LABELS = { sale: "Udhaar sale", payment: "Payment", return: "Return", void: "Sale voided", opening: "Carried over" };

/** A customer's udhaar: what is owed, every entry with its balance, and purchases. */
export function CustomerLedger({ customerId, onClose, onChanged, onEdit }) {
  const { money } = useSettings();
  const toast = useToast();
  const { user } = useAuth();
  const { data, loading, error, refetch } = useResource(
    () => endpoints.customerLedger(customerId), [customerId]);
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("cash");
  // Kept until a payment succeeds, so a retry after a lost reply cannot post twice.
  const [key, setKey] = useState(() => crypto.randomUUID());
  const [saving, setSaving] = useState(false);

  const receive = async (event) => {
    event.preventDefault();
    if (!(Number(amount) > 0)) {
      toast.error("Enter the payment amount.");
      return;
    }
    setSaving(true);
    try {
      const result = await endpoints.receivePayment(customerId, {
        amount: Number(amount), method, idempotency_key: key,
      });
      toast.success(`Payment recorded. Balance ${money(result.balance)}`);
      setAmount("");
      setKey(crypto.randomUUID());
      await refetch();
      onChanged?.();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setSaving(false);
    }
  };

  const customer = data?.customer;
  return (
    <Modal title={customer ? customer.name : "Customer"} onClose={onClose} wide>
      {loading && !data && <Spinner />}
      {error && <ErrorBanner error={error} onRetry={refetch} />}
      {customer && (
        <>
          <div className="page-total">{customer.balance > 0 ? `Owes you ${money(customer.balance)}` : "Owes nothing"}</div>
          <p className="muted">
            {[customer.phone, customer.credit_limit > 0 && `Credit limit ${money(customer.credit_limit)}`,
              customer.discount_percent > 0 && `${customer.discount_percent}% discount on every sale`]
              .filter(Boolean).join(" · ")}
          </p>
          {customer.balance > 0 && (
            <form className="row" onSubmit={receive}>
              <input type="number" step="0.01" min="0" value={amount} placeholder="Amount received"
                aria-label="Amount received" onChange={(event) => setAmount(event.target.value)} />
              <MethodSelect value={method} onChange={setMethod} />
              <Button type="submit" loading={saving}>Receive payment</Button>
            </form>
          )}
          {user?.role !== "cashier" && (
            <div className="table-actions">
              {customer.balance > 0 && <SendWhatsApp kind="reminder" id={customerId} label="Send reminder on WhatsApp" />}
              <SendWhatsApp kind="statement" id={customerId} label="Send statement on WhatsApp" />
            </div>
          )}
          <h3>Udhaar entries</h3>
          {data.entries.length === 0 ? <p className="muted">No udhaar recorded.</p> : (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Date</th><th>Entry</th><th>Receipt</th><th className="num">Amount</th><th className="num">Owed after</th></tr></thead>
                <tbody>
                  {data.entries.map((entry) => (
                    <tr key={entry.id}>
                      <td>{formatDateTime(entry.created_at)}</td>
                      <td>{LABELS[entry.entry_type] ?? entry.entry_type}</td>
                      <td>{entry.receipt_no || ""}</td>
                      <td className="num">{money(entry.amount)}</td>
                      <td className="num">{money(entry.balance_after)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <h3>Bills</h3>
          {data.purchases.length === 0 ? <p className="muted">No purchases yet.</p> : (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Date</th><th>Receipt</th><th className="num">Total</th><th className="num">Paid</th><th /></tr></thead>
                <tbody>
                  {data.purchases.map((sale) => (
                    <tr key={sale.receipt_no}>
                      <td>{formatDateTime(sale.created_at)}</td>
                      <td>{sale.receipt_no}</td>
                      <td className="num">{money(sale.total)}</td>
                      <td className="num">{money(sale.paid)}</td>
                      <td>{saleState(sale)?.label ?? ""}</td>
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
