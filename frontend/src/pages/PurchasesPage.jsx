import { useState } from "react";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { useToast } from "../context/ToastContext";
import { Spinner, ErrorBanner, EmptyState } from "../components/ui/Feedback";
import { Modal } from "../components/ui/Modal";
import { Button } from "../components/ui/Button";
import { MethodSelect } from "../components/ui/MethodSelect";
import { formatDateTime } from "../lib/format";
import { WaitingOrders } from "./OrdersPage";

/** Buying: what is on its way, then what arrived and what went on credit. */
export default function PurchasesPage() {
  const { money } = useSettings();
  const toast = useToast();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [ordering, setOrdering] = useState(false);
  const [openId, setOpenId] = useState(null);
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

  if ((loading && !data) || optionsQuery.loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  if (optionsQuery.error) return <ErrorBanner error={optionsQuery.error} onRetry={optionsQuery.refetch} />;

  const purchases = data?.items ?? [];

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Buying</h2>
        <Button variant="ghost" onClick={() => setOrdering(true)}>New order</Button>
        <Button onClick={() => setDialogOpen(true)}>Record purchase</Button>
      </div>
      <WaitingOrders options={optionsQuery.data} creating={ordering} onCreated={() => setOrdering(false)} onChanged={refetch} />
      <section>
        <h3>Received</h3>
        {purchases.length === 0 ? <p className="muted">No purchases yet.</p> : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr><th>Supplier</th><th>Date</th><th className="num">Total</th><th className="num">Paid at purchase</th><th className="num">On credit</th></tr>
              </thead>
              <tbody>
                {purchases.map((purchase) => {
                  const credit = purchase.paid == null ? 0 : Math.max(0, purchase.total - purchase.paid);
                  const extra = [purchase.ref, purchase.note].filter(Boolean).join(" · ");
                  return (
                    <tr key={purchase.id} className="row-click" onClick={() => setOpenId(purchase.id)}>
                      <td>
                        <button type="button" className="row-link" aria-label={`Open purchase ${purchase.id}`}>
                          {purchase.supplier_name || "No supplier"}
                        </button>
                        {extra && <span className="cell-sub">{extra}</span>}
                      </td>
                      <td>{formatDateTime(purchase.created_at)}</td>
                      <td className="num">{money(purchase.total)}</td>
                      <td className="num">{purchase.paid == null ? "" : money(purchase.paid)}</td>
                      <td className="num">{credit > 0 ? <span className="warn-text">{money(credit)}</span> : ""}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {openId && <PurchaseView id={openId} onClose={() => setOpenId(null)} onChanged={refetch} />}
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

/** One purchase's lines, and goods going back to the supplier. */
function PurchaseView({ id, onClose, onChanged }) {
  const { money } = useSettings();
  const toast = useToast();
  const { data, loading, error, refetch } = useResource(() => endpoints.getPurchase(id), [id]);
  const [qty, setQty] = useState({});
  const [method, setMethod] = useState("cash");
  const [saving, setSaving] = useState(false);
  const [key, setKey] = useState(() => crypto.randomUUID());

  const send = async () => {
    const items = Object.entries(qty).filter(([, v]) => Number(v) > 0)
      .map(([line, v]) => ({ purchase_item_id: Number(line), qty: Number(v) }));
    if (!items.length) {
      toast.error("Enter how many are going back.");
      return;
    }
    setSaving(true);
    try {
      const result = await endpoints.returnPurchase(id, { items, method, idempotency_key: key });
      toast.success(`Returned: ${money(result.credit)} off what you owe, ${money(result.money_back)} back to you`);
      setQty({});
      setKey(crypto.randomUUID());
      await refetch();
      onChanged();
    } catch (err) {
      toast.error(err.message);
    }
    setSaving(false);
  };

  return (
    <Modal title={`Purchase ${data?.ref || id}`} onClose={onClose}>
      {loading && !data ? <Spinner /> : error ? <ErrorBanner error={error} onRetry={refetch} /> : (
        <>
          <p className="muted">{data.supplier_name || "No supplier"} · {formatDateTime(data.created_at)}</p>
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Product</th><th>Bought</th><th>Unit cost</th><th>Returned</th><th>Send back</th></tr></thead>
              <tbody>
                {data.items.map((line) => (
                  <tr key={line.id}>
                    <td>{line.product_name}</td>
                    <td>{line.qty}</td>
                    <td>{money(line.cost_price)}</td>
                    <td>{line.returned}</td>
                    <td>
                      <input type="number" min="0" max={line.qty - line.returned} style={{ width: 80 }}
                        aria-label={`Send back ${line.product_name}`} value={qty[line.id] ?? ""}
                        disabled={line.qty - line.returned <= 0}
                        onChange={(event) => setQty((q) => ({ ...q, [line.id]: event.target.value }))} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="field-group">
            <label htmlFor="return-method">If money comes back, by</label>
            <MethodSelect id="return-method" value={method} onChange={setMethod} />
          </div>
          <div className="modal-actions">
            <Button variant="danger" loading={saving} onClick={send}>Return to supplier</Button>
          </div>
        </>
      )}
    </Modal>
  );
}

function PurchaseDialog({ options, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({
    productId: "", supplierId: "", qty: "1", unitCost: "", paid: "", ref: "", note: "",
  });
  const [method, setMethod] = useState("cash");
  const [saving, setSaving] = useState(false);
  const [key] = useState(() => crypto.randomUUID());
  const set = (field) => (event) => setForm((f) => ({ ...f, [field]: event.target.value }));

  const save = async () => {
    setSaving(true);
    try {
      await endpoints.createPurchase({
        supplier_id: form.supplierId ? Number(form.supplierId) : null,
        ref: form.ref,
        note: form.note,
        paid: form.paid === "" ? null : Number(form.paid),
        method,
        idempotency_key: key,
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
        <label>Paid now (empty means all; the rest is owed to the supplier)</label>
        <input type="number" step="0.01" min="0" aria-label="Paid now" value={form.paid} onChange={set("paid")} />
      </div>
      <div className="field-group">
        <label htmlFor="purchase-method">Paid by</label>
        <MethodSelect id="purchase-method" value={method} onChange={setMethod} />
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
