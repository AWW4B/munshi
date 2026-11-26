import { useState } from "react";
import { useSettings } from "../../context/SettingsContext";
import { Button } from "../../components/ui/Button";
import { FieldGroup, FieldInput } from "../../components/fields/FieldInput";

/** Sticky cart summary with customer, discount and sale custom fields. */
export function CartPanel({
  cart,
  customers,
  saleFields,
  totals,
  onUpdateQty,
  onRemoveLine,
  onCheckout,
}) {
  const { money } = useSettings();
  const [discount, setDiscount] = useState("0");
  const [customerId, setCustomerId] = useState("");
  const [customValues, setCustomValues] = useState({});

  const discountValue = Number(discount) || 0;
  const total = Math.max(0, totals.subtotal - discountValue + totals.tax);

  const setCustomValue = (name, value) =>
    setCustomValues((current) => ({ ...current, [name]: value }));

  return (
    <aside className="cart-panel">
      <div className="card">
        <div className="row">
          <strong className="grow">Current sale</strong>
          <select
            value={customerId}
            onChange={(event) => setCustomerId(event.target.value)}
            aria-label="Customer"
          >
            <option value="">Walk-in customer</option>
            {customers.map((customer) => (
              <option key={customer.id} value={customer.id}>{customer.name}</option>
            ))}
          </select>
        </div>

        <div className="cart-lines">
          {cart.length === 0 && (
            <p className="muted">Cart is empty — tap products to add.</p>
          )}
          {cart.map((line) => (
            <div key={line.productId} className="cart-line">
              <div className="cart-line__info">
                {line.name}
                <div className="muted cart-line__meta">
                  {money(line.price)}
                  {line.taxPercent ? ` +${line.taxPercent}% tax` : ""}
                </div>
              </div>
              <input
                className="cart-line__qty"
                type="number"
                min="1"
                value={line.qty}
                onChange={(event) => onUpdateQty(line.productId, event.target.value)}
                aria-label={`Quantity for ${line.name}`}
              />
              <Button variant="ghost" size="sm" onClick={() => onRemoveLine(line.productId)}>
                ✕
              </Button>
            </div>
          ))}
        </div>

        <div className="cart-totals">
          <div className="cart-totals__row">
            <span className="muted">Subtotal</span>
            <span>{money(totals.subtotal)}</span>
          </div>
          <div className="cart-totals__row">
            <span className="muted">Discount</span>
            <input
              type="number"
              min="0"
              value={discount}
              onChange={(event) => setDiscount(event.target.value)}
              aria-label="Discount"
            />
          </div>
          <div className="cart-totals__row">
            <span className="muted">Tax</span>
            <span>{money(totals.tax)}</span>
          </div>
          <div className="cart-totals__row cart-totals__grand">
            <span>Total</span>
            <span>{money(total)}</span>
          </div>
        </div>

        {saleFields.map((field) => (
          <FieldGroup key={field.name} label={field.name}>
            <FieldInput
              field={field}
              value={customValues[field.name]}
              onChange={setCustomValue}
            />
          </FieldGroup>
        ))}

        <Button
          size="lg"
          className="cart-panel__checkout"
          disabled={cart.length === 0}
          onClick={() =>
            onCheckout({
              discount: discountValue,
              customerId: customerId || null,
              custom: customValues,
            })
          }
        >
          Charge
        </Button>
      </div>
    </aside>
  );
}
