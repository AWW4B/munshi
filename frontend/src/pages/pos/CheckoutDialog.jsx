import { useEffect, useMemo, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useSettings } from "../../context/SettingsContext";
import { useToast } from "../../context/ToastContext";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";

const PAYMENT_METHODS = ["cash", "card", "wallet", "credit"];

/** Take payment and submit the sale. */
export function CheckoutDialog({ cart, totals, checkout, onClose, onCompleted }) {
  const { money } = useSettings();
  const toast = useToast();
  const [method, setMethod] = useState("cash");
  const [paid, setPaid] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const due = useMemo(
    () => Math.max(0, totals.subtotal - (checkout?.discount ?? 0) + totals.tax),
    [totals, checkout],
  );

  useEffect(() => setPaid(due.toFixed(2)), [due]);

  const change = Number(paid) - due;
  const [allowPartial, setAllowPartial] = useState(false);

  const completeSale = async () => {
    setSubmitting(true);
    try {
      const sale = await endpoints.createSale({
        items: cart.map((line) => ({
          product_id: line.productId,
          qty: line.qty,
          unit_price: line.price,
        })),
        discount: checkout?.discount ?? 0,
        customer_id: checkout?.customerId ?? null,
        payments: [{ method, amount: Number(paid) }],
        custom: checkout?.custom ?? {},
        allow_partial: allowPartial,
      });
      onCompleted(sale);
    } catch (err) {
      toast.error(err.message);
      setSubmitting(false);
    }
  };

  return (
    <Modal title={`Charge ${money(due)}`} onClose={onClose}>
      <div className="field-group">
        <label htmlFor="pay-amount">Amount paid</label>
        <input
          id="pay-amount"
          type="number"
          step="0.01"
          value={paid}
          autoFocus
          onFocus={(event) => event.target.select()}
          onChange={(event) => setPaid(event.target.value)}
        />
      </div>
      <div className="field-group">
        <label htmlFor="pay-method">Method</label>
        <select
          id="pay-method"
          value={method}
          onChange={(event) => setMethod(event.target.value)}
        >
          {PAYMENT_METHODS.map((option) => (
            <option key={option} value={option}>{option}</option>
          ))}
        </select>
      </div>
      <p className="muted">
        {change >= 0 ? `Change due: ${money(change)}` : `Remaining: ${money(-change)}`}
      </p>
      {change < 0 && (
        <label className="field-editor__flags" style={{ marginBottom: 12 }}>
          <input
            type="checkbox"
            checked={allowPartial}
            onChange={(event) => setAllowPartial(event.target.checked)}
          />{" "}
          Leave the balance open (partial payment)
        </label>
      )}
      <Button
        size="lg"
        className="full-width"
        loading={submitting}
        onClick={completeSale}
      >
        Complete sale
      </Button>
    </Modal>
  );
}
