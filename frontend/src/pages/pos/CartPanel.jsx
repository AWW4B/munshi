import { useState } from "react";
import { useSettings } from "../../context/SettingsContext";
import { useAuth } from "../../context/AuthContext";
import { Button } from "../../components/ui/Button";
import { FieldGroup, FieldInput } from "../../components/fields/FieldInput";

/** The bill: customer, lines, discounts and the Charge button with its amount. */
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
  held,
  onShowHeld,
}) {
  const { money } = useSettings();
  const { user } = useAuth();
  const mayDiscount = user?.role !== "cashier";
  const [open, setOpen] = useState(null); // the line whose discount box is showing
  const [discounting, setDiscounting] = useState(false);
  const customer = customers.find((c) => String(c.id) === draft.customerId);
  const typed = Number(draft.discount) || 0;
  const standing = totals.standing > typed;

  const setCustomValue = (name, value) =>
    onDraft({ custom: { ...draft.custom, [name]: value } });

  return (
    <aside className="cart-panel">
      <div className="card">
        <label htmlFor="pos-customer">Customer</label>
        <select
          id="pos-customer"
          value={draft.customerId}
          onChange={(event) => onDraft({ customerId: event.target.value })}
          aria-label="Customer"
        >
          <option value="">Walk-in customer</option>
          {customers.map((entry) => (
            <option key={entry.id} value={String(entry.id)}>{entry.name}</option>
          ))}
        </select>

        <div className="cart-lines">
          {cart.length === 0 && (
            <p className="muted">Scan or press a product to add it.</p>
          )}
          {cart.map((line) => (
            <div key={line.productId} className="cart-line">
              <div className="cart-line__top">
                <button type="button" className="cart-line__name" disabled={!mayDiscount}
                  aria-expanded={open === line.productId}
                  onClick={() => setOpen(open === line.productId ? null : line.productId)}>
                  {line.name}
                  <span className="cell-sub">
                    {money(line.price)} each
                    {line.taxPercent ? `, ${line.taxPercent}% tax` : ""}
                    {line.discount ? `, ${money(line.discount)} off` : ""}
                  </span>
                </button>
                <button type="button" className="link-btn" aria-label={`Remove ${line.name}`}
                  onClick={() => onRemoveLine(line.productId)}>✕</button>
              </div>
              <div className="cart-line__foot">
                <span className="stepper">
                  <button type="button" aria-label={`One less ${line.name}`} disabled={line.qty <= 1}
                    onClick={() => onUpdateLine(line.productId, { qty: Math.max(1, line.qty - 1) })}>−</button>
                  <input
                    type="number"
                    min="1"
                    value={line.qty}
                    onChange={(event) => onUpdateLine(line.productId, { qty: Math.max(1, Number(event.target.value) || 1) })}
                    aria-label={`Quantity for ${line.name}`}
                  />
                  <button type="button" aria-label={`One more ${line.name}`}
                    onClick={() => onUpdateLine(line.productId, { qty: line.qty + 1 })}>+</button>
                </span>
                <span>{money(Math.max(0, line.qty * line.price - (line.discount || 0)))}</span>
              </div>
              {mayDiscount && open === line.productId && (
                <label className="cart-line__discount">
                  Line discount
                  <input
                    type="number"
                    min="0"
                    autoFocus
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
          ))}
        </div>

        <div className="cart-totals">
          <div className="cart-totals__row">
            <span>Subtotal</span>
            <span>{money(totals.subtotal)}</span>
          </div>
          {totals.discount > 0 && (
            <div className="cart-totals__row">
              <span>{standing ? `${customer?.name}’s discount (${totals.percent}%)` : "Discount"}</span>
              <span>− {money(totals.discount)}</span>
            </div>
          )}
          {mayDiscount && cart.length > 0 && (discounting || typed > 0 ? (
            <div className="cart-totals__row">
              <label htmlFor="pos-discount">Discount on the bill</label>
              <input
                id="pos-discount"
                type="number"
                min="0"
                autoFocus={discounting}
                value={draft.discount === "0" ? "" : draft.discount}
                placeholder="0"
                onChange={(event) => onDraft({ discount: event.target.value })}
                aria-label="Discount"
              />
            </div>
          ) : (
            <div className="cart-totals__row">
              <button type="button" className="link-btn" onClick={() => setDiscounting(true)}>Add discount</button>
            </div>
          ))}
          {totals.tax > 0 && (
            <div className="cart-totals__row">
              <span>Tax</span>
              <span>{money(totals.tax)}</span>
            </div>
          )}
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
          {cart.length ? `Charge ${money(totals.due)}` : "Charge"}
        </Button>
        <div className="cart-panel__aside">
          {cart.length > 0 && <Button variant="ghost" onClick={onHold}>Hold sale</Button>}
          {held > 0 && <Button variant="ghost" onClick={onShowHeld}>Held ({held})</Button>}
        </div>
      </div>
    </aside>
  );
}
