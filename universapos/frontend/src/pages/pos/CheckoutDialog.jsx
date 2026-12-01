import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useSettings } from "../../context/SettingsContext";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { MethodSelect } from "../../components/ui/MethodSelect";

/** Take payment, in one or several methods, and submit the sale. */
export function CheckoutDialog({ cart, totals, checkout, onClose, onCompleted }) {
  const { money } = useSettings();
  const { user } = useAuth();
  const toast = useToast();
  const due = totals.due;
  const [parts, setParts] = useState([{ method: "cash", amount: due.toFixed(2) }]);
  const [submitting, setSubmitting] = useState(false);
  const [allowPartial, setAllowPartial] = useState(false);
  const [limit, setLimit] = useState(""); // the server's words when the sale passes a credit limit
  const [overLimit, setOverLimit] = useState(false);

  const paid = parts.reduce((sum, part) => sum + (Number(part.amount) || 0), 0);
  const change = Math.round((paid - due) * 100) / 100;
  const hasCustomer = Boolean(checkout?.customerId);
  // One key per checkout: sending the same sale twice records it once.
  const [saleKey] = useState(() => crypto.randomUUID());
  const set = (index, change_) => setParts((all) => all.map((p, i) => (i === index ? { ...p, ...change_ } : p)));

  const completeSale = async () => {
    setSubmitting(true);
    try {
      const sale = await endpoints.createSale({
        items: cart.map((line) => ({
          product_id: line.productId,
          qty: line.qty,
          unit_price: line.price,
          discount: line.discount || 0,
        })),
        discount: checkout?.discount ?? 0,
        customer_id: checkout?.customerId ?? null,
        payments: parts.filter((p) => Number(p.amount) > 0).map((p) => ({ method: p.method, amount: Number(p.amount) })),
        // a refused request keeps no key, so the allowed retry may use the same one
        idempotency_key: saleKey,
        custom: checkout?.custom ?? {},
        allow_partial: allowPartial,
        over_limit: overLimit,
      });
      onCompleted(sale);
    } catch (err) {
      if (err.message.startsWith("Over the credit limit")) setLimit(err.message);
      else toast.error(err.message);
      setSubmitting(false);
    }
  };

  return (
    <Modal title={`Charge ${money(due)}`} onClose={onClose}>
      <dl className="statement pay-figures">
        <div><dt>Total</dt><dd>{money(due)}</dd></div>
        <div className={change < 0 ? "warn-text" : ""} role="status">
          <dt>{change >= 0 ? "Change due" : "Remaining"}</dt><dd>{money(Math.abs(change))}</dd>
        </div>
      </dl>
      {parts.map((part, index) => (
        <div className="pay-part" key={index}>
          <div className="field-group">
            <label htmlFor={index ? `pay-amount-${index}` : "pay-amount"}>Money received</label>
            <input
              id={index ? `pay-amount-${index}` : "pay-amount"}
              type="number"
              step="0.01"
              min="0"
              value={part.amount}
              autoFocus={index === 0}
              onFocus={(event) => event.target.select()}
              onChange={(event) => set(index, { amount: event.target.value })}
            />
          </div>
          <div className="field-group">
            <label htmlFor={index ? `pay-method-${index}` : "pay-method"}>Method</label>
            <MethodSelect id={index ? `pay-method-${index}` : "pay-method"} value={part.method}
              onChange={(method) => set(index, { method })} />
          </div>
          {index > 0 && (
            <Button variant="ghost" size="sm" aria-label={`Remove payment ${index + 1}`}
              onClick={() => setParts((all) => all.filter((_, i) => i !== index))}>✕</Button>
          )}
        </div>
      ))}
      <Button variant="ghost" size="sm"
        onClick={() => setParts((all) => [...all, { method: "cash", amount: change < 0 ? (-change).toFixed(2) : "0" }])}>
        + Another method
      </Button>
      {change < 0 && !hasCustomer && (
        <p className="muted" role="status">
          To leave a balance (udhaar), close this and choose the customer first.
        </p>
      )}
      {hasCustomer && paid > 0 && (
        <Button variant="ghost" size="sm" onClick={() => { setParts([{ method: "cash", amount: "0" }]); setAllowPartial(true); }}>
          All on udhaar
        </Button>
      )}
      {change < 0 && hasCustomer && (
        <label className="field-editor__flags" style={{ marginBottom: 12 }}>
          <input
            type="checkbox"
            checked={allowPartial}
            onChange={(event) => setAllowPartial(event.target.checked)}
          />{" "}
          Add the balance to the customer&apos;s udhaar
        </label>
      )}
      {limit && (
        <div role="alert">
          <p className="muted">{limit}</p>
          {user?.role !== "cashier" && (
            <label className="field-editor__flags" style={{ marginBottom: 12 }}>
              <input type="checkbox" checked={overLimit} onChange={(event) => setOverLimit(event.target.checked)} />{" "}
              Allow over the limit
            </label>
          )}
        </div>
      )}
      <Button
        size="lg"
        className="full-width"
        loading={submitting}
        disabled={change < 0 && !(hasCustomer && allowPartial)}
        onClick={completeSale}
      >
        Complete sale
      </Button>
    </Modal>
  );
}
