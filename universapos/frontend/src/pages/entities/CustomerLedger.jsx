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

const LABELS = { sale: "Udhaar sale", payment: "Payment", return: "Return", void: "Sale voided", opening: "Carried over" };

/** A customer's udhaar: what is owed, every entry with its balance, and purchases. */
export function CustomerLedger({ customerId, onClose, onChanged }) {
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
    <Modal title={customer ? `Ledger: ${customer.name}` : "Ledger"} onClose={onClose} wide>
      {loading && !data && <Spinner />}
      {error && <ErrorBanner error={error} onRetry={refetch} />}
      {customer && (
        <>
          <p><strong>Owes: {money(customer.balance)}</strong></p>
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
                <thead><tr><th>Date</th><th>Entry</th><th>Receipt</th><th>Amount</th><th>Balance</th></tr></thead>
                <tbody>
                  {data.entries.map((entry) => (
                    <tr key={entry.id}>
                      <td>{formatDateTime(entry.created_at)}</td>
                      <td>{LABELS[entry.entry_type] ?? entry.entry_type}</td>
                      <td>{entry.receipt_no || ""}</td>
                      <td>{money(entry.amount)}</td>
                      <td>{money(entry.balance_after)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <h3>Purchases</h3>
          {data.purchases.length === 0 ? <p className="muted">No purchases yet.</p> : (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Date</th><th>Receipt</th><th>Total</th><th>Paid</th><th>Status</th></tr></thead>
                <tbody>
                  {data.purchases.map((sale) => (
                    <tr key={sale.receipt_no}>
                      <td>{formatDateTime(sale.created_at)}</td>
                      <td>{sale.receipt_no}</td>
                      <td>{money(sale.total)}</td>
                      <td>{money(sale.paid)}</td>
                      <td>{sale.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </Modal>
  );
}
