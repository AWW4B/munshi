import { useState } from "react";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useToast } from "../context/ToastContext";
import { Spinner, ErrorBanner } from "../components/ui/Feedback";
import { Modal } from "../components/ui/Modal";
import { Button } from "../components/ui/Button";
import { formatDateTime } from "../lib/format";

// the server's short reasons in everyday words; anything else was typed by a person
const REASONS = { sale: "Sold", purchase: "Bought", return: "Returned by customer", void: "Sale cancelled",
  purchase_return: "Sent back to supplier", opening: "Opening stock" };

/** Stock history: why the system's count is what it is. */
export default function StockPage() {
  const toast = useToast();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [productId, setProductId] = useState("");
  const productsQuery = useResource(
    (signal) => endpoints.listEntity("products", { page_size: 200 }, { signal }),
    [],
  );
  const movementsQuery = useResource(
    (signal) => endpoints.listMovements({ page_size: 100, ...(productId && { product_id: productId }) }, { signal }),
    [productId],
  );

  if (productsQuery.loading || (movementsQuery.loading && !movementsQuery.data)) return <Spinner />;
  if (productsQuery.error) return <ErrorBanner error={productsQuery.error} onRetry={productsQuery.refetch} />;
  if (movementsQuery.error) return <ErrorBanner error={movementsQuery.error} onRetry={movementsQuery.refetch} />;

  const products = productsQuery.data?.items ?? [];
  const movements = movementsQuery.data?.items ?? [];

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Stock history</h2>
        <Button onClick={() => setDialogOpen(true)}>Adjust stock</Button>
      </div>
      <div className="range">
        <label>Product
          <select value={productId} onChange={(event) => setProductId(event.target.value)}>
            <option value="">All products</option>
            {products.map((product) => <option key={product.id} value={product.id}>{product.name}</option>)}
          </select>
        </label>
      </div>

      {movements.length === 0 ? <p className="muted">No stock changes yet.</p> : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>When</th><th>Product</th><th>What happened</th><th>By</th><th className="num">Change</th></tr>
            </thead>
            <tbody>
              {movements.map((movement, index) => (
                <tr key={movement.id ?? index}>
                  <td>{formatDateTime(movement.created_at)}</td>
                  <td>{movement.product_name || movement.product}</td>
                  <td>{REASONS[movement.reason] ?? movement.reason}{movement.receipt_no ? ` · ${movement.receipt_no}` : ""}</td>
                  <td>{movement.user_name}</td>
                  <td className={`num ${movement.qty >= 0 ? "money-good" : "money-bad"}`}>
                    {movement.qty > 0 ? "+" : ""}{movement.qty}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {dialogOpen && (
        <AdjustDialog
          products={products}
          onClose={() => setDialogOpen(false)}
          onSaved={() => {
            setDialogOpen(false);
            toast.success("Stock updated");
            productsQuery.refetch();
            movementsQuery.refetch();
          }}
        />
      )}
    </>
  );
}

function AdjustDialog({ products, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({ productId: "", change: "0", reason: "" });
  const [saving, setSaving] = useState(false);
  const [key] = useState(() => crypto.randomUUID()); // one change per dialog
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  const apply = async () => {
    setSaving(true);
    try {
      await endpoints.adjustStock({
        product_id: Number(form.productId),
        qty: Number(form.change),
        reason: form.reason,
        idempotency_key: key,
      });
      onSaved();
    } catch (err) {
      toast.error(err.message);
      setSaving(false);
    }
  };

  return (
    <Modal title="Adjust stock" onClose={onClose}>
      <div className="field-group">
        <label>Product</label>
        <select value={form.productId} onChange={set("productId")}>
          <option value="" />
          {products.map((product) => (
            <option key={product.id} value={product.id}>
              {product.name} (stock {product.stock_qty})
            </option>
          ))}
        </select>
      </div>
      <div className="field-group">
        <label>Change (+ in / − out)</label>
        <input type="number" value={form.change} onChange={set("change")} />
      </div>
      <div className="field-group">
        <label>Reason</label>
        <input placeholder="Count correction, damage…" value={form.reason} onChange={set("reason")} />
      </div>
      <div className="modal-actions">
        <Button loading={saving} onClick={apply}>Apply</Button>
      </div>
    </Modal>
  );
}
