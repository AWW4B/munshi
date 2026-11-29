import { useState } from "react";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { useToast } from "../context/ToastContext";
import { Spinner, ErrorBanner } from "../components/ui/Feedback";
import { Modal } from "../components/ui/Modal";
import { Button } from "../components/ui/Button";

export default function StockPage() {
  const { money } = useSettings();
  const toast = useToast();
  const [dialogOpen, setDialogOpen] = useState(false);
  const productsQuery = useResource(
    (signal) => endpoints.listEntity("products", { page_size: 200 }, { signal }),
    [],
  );
  const movementsQuery = useResource(
    (signal) => endpoints.listMovements({ page_size: 50 }, { signal }),
    [],
  );

  if (productsQuery.loading || movementsQuery.loading) return <Spinner />;
  if (productsQuery.error) return <ErrorBanner error={productsQuery.error} onRetry={productsQuery.refetch} />;
  if (movementsQuery.error) return <ErrorBanner error={movementsQuery.error} onRetry={movementsQuery.refetch} />;

  const products = productsQuery.data?.items ?? [];
  const movements = movementsQuery.data?.items ?? [];

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Stock</h2>
        <Button onClick={() => setDialogOpen(true)}>+ Adjust stock</Button>
      </div>

      <table className="data-table">
        <thead>
          <tr><th>Product</th><th>Stock</th><th>Cost</th><th>Price</th><th>Status</th></tr>
        </thead>
        <tbody>
          {products.map((product) => (
            <tr key={product.id}>
              <td>{product.name}</td>
              <td>{product.stock_qty}</td>
              <td>{money(product.cost_price)}</td>
              <td>{money(product.sale_price)}</td>
              <td>
                <span className={`tag ${product.stock_qty <= product.min_stock ? "tag--danger" : "tag--ok"}`}>
                  {product.stock_qty <= product.min_stock ? "low" : "ok"}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3 className="section-heading">Recent movements</h3>
      <table className="data-table">
        <thead>
          <tr><th>When</th><th>Product</th><th>Change</th><th>Reason</th></tr>
        </thead>
        <tbody>
          {movements.map((movement, index) => (
            <tr key={movement.id ?? index}>
              <td>{movement.created_at?.slice(0, 16).replace("T", " ")}</td>
              <td>{movement.product_name || movement.product}</td>
              <td className={movement.qty >= 0 ? "text-success" : "text-danger"}>
                {movement.qty > 0 ? "+" : ""}{movement.qty}
              </td>
              <td>{movement.reason}</td>
            </tr>
          ))}
        </tbody>
      </table>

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
