import { useSettings } from "../../context/SettingsContext";
import { useAuth } from "../../context/AuthContext";
import { Button } from "../../components/ui/Button";
import { FieldGroup, FieldInput } from "../../components/fields/FieldInput";

/** Sticky cart summary with customer, discounts and sale custom fields. */
export function CartPanel({
  cart,
  customers,
  saleFields,
  totals,
  draft,
  onDraft,
  onUpdateLine,
  onRemoveLine,
  onHold,
  onCheckout,
}) {
  const { money } = useSettings();
  const { user } = useAuth();
  const mayDiscount = user?.role !== "cashier";

  const setCustomValue = (name, value) =>
    onDraft({ custom: { ...draft.custom, [name]: value } });

  return (
    <aside className="cart-panel">
      <div className="card">
        <div className="row">
          <strong className="grow">Current sale</strong>
          <select
            value={draft.customerId}
            onChange={(event) => onDraft({ customerId: event.target.value })}
            aria-label="Customer"
          >
            <option value="">Walk-in customer</option>
            {customers.map((customer) => (
              <option key={customer.id} value={String(customer.id)}>{customer.name}</option>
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
                {mayDiscount && (
                  <label className="cart-line__discount">
                    Off this line
                    <input
                      type="number"
                      min="0"
                      value={line.discount || ""}
                      placeholder="0"
                      aria-label={`Discount for ${line.name}`}
                      onChange={(event) => onUpdateLine(line.productId, {
                        discount: Math.min(Math.max(0, Number(event.target.value) || 0), line.qty * line.price),
                      })}
                    />
                  </label>
                )}
              </div>
              <input
                className="cart-line__qty"
                type="number"
                min="1"
                value={line.qty}
                onChange={(event) => onUpdateLine(line.productId, { qty: Math.max(1, Number(event.target.value) || 1) })}
                aria-label={`Quantity for ${line.name}`}
              />
              <Button variant="ghost" size="sm" aria-label={`Remove ${line.name}`} onClick={() => onRemoveLine(line.productId)}>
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
              value={totals.standing > (Number(draft.discount) || 0) ? totals.discount : draft.discount}
              disabled={!mayDiscount}
              title={mayDiscount ? undefined : "A manager or the owner gives discounts"}
              onChange={(event) => onDraft({ discount: event.target.value })}
              aria-label="Discount"
            />
          </div>
          <div className="cart-totals__row">
            <span className="muted">Tax</span>
            <span>{money(totals.tax)}</span>
          </div>
          <div className="cart-totals__row cart-totals__grand">
            <span>Total</span>
            <span>{money(totals.due)}</span>
          </div>
        </div>

        {saleFields.map((field) => (
          <FieldGroup key={field.name} label={field.name}>
            <FieldInput
              field={field}
              value={draft.custom[field.name]}
              onChange={setCustomValue}
            />
          </FieldGroup>
        ))}

        <Button
          size="lg"
          className="cart-panel__checkout"
          disabled={cart.length === 0}
          onClick={onCheckout}
        >
          Charge
        </Button>
        <Button variant="ghost" className="cart-panel__checkout" disabled={cart.length === 0} onClick={onHold}>
          Hold sale
        </Button>
      </div>
    </aside>
  );
}
