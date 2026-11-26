import { useState } from "react";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { useToast } from "../context/ToastContext";
import { Spinner, ErrorBanner } from "../components/ui/Feedback";
import { Modal } from "../components/ui/Modal";
import { Button } from "../components/ui/Button";
import { formatDateTime } from "../lib/format";

export default function PurchasesPage() {
  const { money } = useSettings();
  const toast = useToast();
  const [dialogOpen, setDialogOpen] = useState(false);
  const { data, loading, error, refetch } = useResource(
    (signal) => endpoints.listPurchases({ page_size: 50 }, { signal }),
    [],
  );
  const optionsQuery = useResource(async (signal) => {
    const [suppliers, products] = await Promise.all([
      endpoints.listEntity("suppliers", { page_size: 200 }, { signal }),
      endpoints.listEntity("products", { page_size: 200 }, { signal }),
    ]);
    return { suppliers: suppliers.items, products: products.items };
  }, []);

  if (loading || optionsQuery.loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  if (optionsQuery.error) return <ErrorBanner error={optionsQuery.error} onRetry={optionsQuery.refetch} />;

  const purchases = data?.items ?? [];
  const products = optionsQuery.data?.products ?? [];

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Purchases (stock in)</h2>
        <Button onClick={() => setDialogOpen(true)}>+ Record purchase</Button>
      </div>
      <table className="data-table">
        <thead>
          <tr><th>Date</th><th>Supplier</th><th>Reference</th><th>Items</th><th>Note</th><th>Total</th></tr>
        </thead>
        <tbody>
          {purchases.map((purchase) => (
            <tr key={purchase.id}>
              <td>{formatDateTime(purchase.created_at)}</td>
              <td>{purchase.supplier_name || purchase.supplier || "—"}</td>
              <td>{purchase.ref || "—"}</td>
              <td><PurchaseLines purchase={purchase} products={products} money={money} /></td>
              <td>{purchase.note || "—"}</td>
              <td>{money(purchase.total ?? purchase.total_cost)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {dialogOpen && (
        <PurchaseDialog
          options={optionsQuery.data}
          onClose={() => setDialogOpen(false)}
          onSaved={() => {
            setDialogOpen(false);
            toast.success("Stock added");
            refetch();
          }}
        />
      )}
    </>
  );
}

function PurchaseLines({ purchase, products, money }) {
  // The purchase list is header-based. Newer API responses may include its
  // lines; retain a fallback for the old single-line response shape too.
  const lines = purchase.items?.length
    ? purchase.items
    : purchase.product
      ? [{ product: purchase.product, qty: purchase.qty, total: purchase.total_cost }]
      : [];
  if (!lines.length) return "—";
  return lines.map((line, index) => {
    const product = products.find((item) => item.id === line.product_id);
    const name = line.product_name || line.name_snapshot || line.product || product?.name ||
      (line.product_id ? `Product #${line.product_id}` : "Item");
    const cost = line.cost_price ?? line.unit_cost;
    return (
      <div key={line.id ?? `${line.product_id}-${index}`}>
        {name}: {line.qty}
        {cost !== undefined && cost !== null ? ` × ${money(cost)}` : ""}
        {line.total !== undefined && line.total !== null ? ` = ${money(line.total)}` : ""}
      </div>
    );
  });
}

function PurchaseDialog({ options, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({
    productId: "", supplierId: "", qty: "1", unitCost: "", ref: "", note: "",
  });
  const [saving, setSaving] = useState(false);
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  const save = async () => {
    setSaving(true);
    try {
      await endpoints.createPurchase({
        supplier_id: form.supplierId ? Number(form.supplierId) : null,
        ref: form.ref,
        note: form.note,
        items: [{
          product_id: Number(form.productId),
          qty: Number(form.qty),
          cost_price: form.unitCost === "" ? null : Number(form.unitCost),
        }],
      });
      onSaved();
    } catch (err) {
      toast.error(err.message);
      setSaving(false);
    }
  };

  return (
    <Modal title="Record purchase" onClose={onClose}>
      <div className="field-group">
        <label>Product</label>
        <select value={form.productId} onChange={set("productId")}>
          <option value="" />
          {(options?.products ?? []).map((product) => (
            <option key={product.id} value={product.id}>{product.name}</option>
          ))}
        </select>
      </div>
      <div className="field-group">
        <label>Supplier (optional)</label>
        <select value={form.supplierId} onChange={set("supplierId")}>
          <option value="" />
          {(options?.suppliers ?? []).map((supplier) => (
            <option key={supplier.id} value={supplier.id}>{supplier.name}</option>
          ))}
        </select>
      </div>
      <div className="field-group">
        <label>Reference</label>
        <input value={form.ref} onChange={set("ref")} />
      </div>
      <div className="field-group">
        <label>Quantity</label>
        <input type="number" min="1" value={form.qty} onChange={set("qty")} />
      </div>
      <div className="field-group">
        <label>Unit cost</label>
        <input type="number" step="0.01" value={form.unitCost} onChange={set("unitCost")} />
      </div>
      <div className="field-group">
        <label>Note</label>
        <input value={form.note} onChange={set("note")} />
      </div>
      <div className="modal-actions">
        <Button loading={saving} onClick={save}>Save</Button>
      </div>
    </Modal>
  );
}
