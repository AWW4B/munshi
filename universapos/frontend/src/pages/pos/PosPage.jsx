import { useCallback, useMemo, useRef, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { formatDateTime } from "../../lib/format";
import { ProductGrid } from "./ProductGrid";
import { CartPanel } from "./CartPanel";
import { CheckoutDialog } from "./CheckoutDialog";
import { ReceiptDialog } from "./ReceiptDialog";

const EMPTY = { discount: "0", customerId: "", custom: {} };

/** All pages: a product that is not loaded cannot be found or scanned. */
async function everyProduct() {
  const items = [];
  for (let page = 1; ; page += 1) {
    const reply = await endpoints.listEntity("products", { page, page_size: 200 });
    items.push(...(reply.items ?? []));
    if ((reply.items ?? []).length < 200 || items.length >= (reply.total ?? 0)) return { items };
  }
}

/**
 * Point-of-sale screen: browse/scan products, build a cart, take payment
 * and print a receipt. A cart can be held and resumed; a sale only exists
 * once payment completes.
 */
export default function PosPage() {
  const toast = useToast();
  const [cart, setCart] = useState([]);
  const [draft, setDraft] = useState(EMPTY);
  const [checkout, setCheckout] = useState(null);
  const [completedSaleId, setCompletedSaleId] = useState(null);
  const [showHeld, setShowHeld] = useState(false);
  const holding = useRef(null); // one key per held cart: pressing twice holds it once

  const productsQuery = useResource(() => everyProduct(), []);
  const categoriesQuery = useResource(
    () => endpoints.listCategories({ page_size: 200 }),
    [],
  );
  const customersQuery = useResource(
    () => endpoints.listEntity("customers", { page_size: 200 }),
    [],
  );
  const saleFieldsQuery = useResource(() => endpoints.saleFields(), []);
  const heldQuery = useResource(() => endpoints.heldSales(), []);

  const products = productsQuery.data?.items ?? [];
  const categories = categoriesQuery.data?.items ?? [];
  const customers = useMemo(() => customersQuery.data?.items ?? [], [customersQuery.data]);
  const saleFields = saleFieldsQuery.data?.fields ?? [];
  const held = heldQuery.data?.items ?? [];

  const loading =
    productsQuery.loading || categoriesQuery.loading || customersQuery.loading;
  const error = productsQuery.error ?? categoriesQuery.error ?? customersQuery.error;

  const addToCart = useCallback((product) => {
    setCart((current) => {
      const existing = current.find((line) => line.productId === product.id);
      if (existing) {
        return current.map((line) =>
          line.productId === product.id
            ? { ...line, qty: line.qty + 1 }
            : line,
        );
      }
      return [
        ...current,
        {
          productId: product.id,
          name: product.name,
          price: product.sale_price,
          taxPercent: product.tax_percent ?? 0,
          qty: 1,
          discount: 0,
        },
      ];
    });
  }, []);

  const updateLine = useCallback((productId, change) => {
    setCart((current) =>
      current.map((line) => (line.productId === productId ? { ...line, ...change } : line)),
    );
  }, []);

  const removeLine = useCallback((productId) => {
    setCart((current) => current.filter((line) => line.productId !== productId));
  }, []);

  // The same rules as the shop server: line discounts first, then the order discount, tax on what is left.
  const totals = useMemo(() => {
    const bases = cart.map((line) => Math.max(0, line.qty * line.price - (line.discount || 0)));
    const subtotal = bases.reduce((sum, base) => sum + base, 0);
    // the customer's own discount is the least that applies
    const percent = Number(customers.find((c) => String(c.id) === draft.customerId)?.discount_percent) || 0;
    const standing = Math.round(subtotal * percent + Number.EPSILON) / 100;
    const discount = Math.min(Math.max(Number(draft.discount) || 0, standing), subtotal);
    const tax = cart.reduce((sum, line, i) => {
      const net = subtotal ? bases[i] - (discount * bases[i]) / subtotal : 0;
      return sum + (net * line.taxPercent) / 100;
    }, 0);
    const rounded = (value) => Math.round(value * 100) / 100;
    return { subtotal: rounded(subtotal), discount, standing, percent, tax: rounded(tax), due: rounded(subtotal - discount + tax) };
  }, [cart, draft.discount, draft.customerId, customers]);

  const clear = () => {
    setCart([]);
    setDraft(EMPTY);
    setCheckout(null);
    holding.current = null;
  };

  const handleSaleCompleted = (sale) => {
    clear();
    setCompletedSaleId(sale.id);
    productsQuery.refetch();
    customersQuery.refetch();
  };

  const hold = async () => {
    holding.current ??= crypto.randomUUID();
    try {
      const who = customers.find((c) => String(c.id) === draft.customerId)?.name;
      await endpoints.holdSale({
        label: who || cart.map((line) => line.name).join(", "),
        cart: { lines: cart, ...draft },
        idempotency_key: holding.current,
      });
      clear();
      toast.success("Sale held");
      heldQuery.refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };

  const take = async (entry, resume) => {
    try {
      const { cart: saved } = await endpoints.takeHeldSale(entry.id);
      if (resume) {
        const { lines, ...rest } = saved;
        setCart(lines);
        setDraft({ ...EMPTY, ...rest });
        setShowHeld(false);
      }
    } catch (err) {
      toast.error(err.message);
    }
    heldQuery.refetch();
  };

  if (loading && !productsQuery.data) return <Spinner label="Loading sale screen…" />;
  if (error) return <ErrorBanner error={error} onRetry={productsQuery.refetch} />;

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Sale <span className="muted page-subtitle">— scan a barcode or tap a product</span></h2>
        <Button variant="ghost" disabled={held.length === 0} onClick={() => setShowHeld(true)}>
          Held sales ({held.length})
        </Button>
      </div>
      <div className="pos-layout">
        <ProductGrid
          products={products}
          categories={categories}
          onSelect={addToCart}
        />
        <CartPanel
          cart={cart}
          customers={customers}
          saleFields={saleFields}
          totals={totals}
          draft={draft}
          onDraft={(change) => setDraft((d) => ({ ...d, ...change }))}
          onUpdateLine={updateLine}
          onRemoveLine={removeLine}
          onHold={hold}
          onCheckout={() => setCheckout({ discount: totals.discount, customerId: draft.customerId || null, custom: draft.custom })}
        />
      </div>

      {showHeld && (
        <Modal title="Held sales" onClose={() => setShowHeld(false)}>
          {held.length === 0 ? <EmptyState title="Nothing is held" /> : (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>For</th><th>Held</th><th>Items</th><th /></tr></thead>
                <tbody>
                  {held.map((entry) => (
                    <tr key={entry.id}>
                      <td>{entry.label}</td>
                      <td>{formatDateTime(entry.created_at)} · {entry.username}</td>
                      <td>{entry.cart.lines.length}</td>
                      <td>
                        <div className="table-actions">
                          <Button size="sm" disabled={cart.length > 0} onClick={() => take(entry, true)}>Resume</Button>
                          <Button variant="ghost" size="sm" onClick={() => take(entry, false)}>Discard</Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {cart.length > 0 && <p className="muted">Hold or finish the current sale before resuming another.</p>}
        </Modal>
      )}
      {checkout && (
        <CheckoutDialog
          cart={cart}
          totals={totals}
          checkout={checkout}
          onClose={() => setCheckout(null)}
          onCompleted={handleSaleCompleted}
        />
      )}
      {completedSaleId && (
        <ReceiptDialog
          saleId={completedSaleId}
          onClose={() => setCompletedSaleId(null)}
        />
      )}
    </>
  );
}
