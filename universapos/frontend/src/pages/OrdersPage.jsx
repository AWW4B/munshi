import { useState } from "react";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { useToast } from "../context/ToastContext";
import { useConfirm } from "../context/ConfirmContext";
import { Spinner, ErrorBanner, EmptyState } from "../components/ui/Feedback";
import { Modal } from "../components/ui/Modal";
import { Button } from "../components/ui/Button";
import { MethodSelect } from "../components/ui/MethodSelect";
import { SendWhatsApp } from "../components/ui/SendWhatsApp";
import { formatDateTime } from "../lib/format";

/** Purchase orders: what was asked for, and what actually arrived. Only arrivals change stock. */
export default function OrdersPage() {
  const { money } = useSettings();
  const toast = useToast();
  const confirm = useConfirm();
  const [editing, setEditing] = useState(null); // {} for new, an order to change
  const [receiving, setReceiving] = useState(null);
  const { data, loading, error, refetch } = useResource(() => endpoints.orders(), []);
  const options = useResource(async () => {
    const [suppliers, products] = await Promise.all([
      endpoints.listEntity("suppliers", { page_size: 200 }),
      endpoints.listEntity("products", { page_size: 200 }),
    ]);
    return { suppliers: suppliers.items, products: products.items };
  }, []);

  if ((loading && !data) || options.loading) return <Spinner />;
  if (error || options.error) return <ErrorBanner error={error || options.error} onRetry={refetch} />;

  const cancel = async (order) => {
    if (!(await confirm({
      title: "Cancel this order?", message: "Goods already received stay in stock.", confirmLabel: "Cancel order", danger: true,
    }))) return;
    try {
      await endpoints.cancelOrder(order.id);
      refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };
  const done = (message) => { setEditing(null); setReceiving(null); toast.success(message); refetch(); };

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Orders</h2>
        <Button onClick={() => setEditing({})}>+ New order</Button>
      </div>
      {data.items.length === 0 ? <EmptyState title="No orders yet" hint="An order lists what you asked a supplier for." /> : (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Order</th><th>Supplier</th><th>Products</th><th>Expected cost</th><th>Status</th><th /></tr></thead>
            <tbody>
              {data.items.map((order) => (
                <tr key={order.id}>
                  <td>PO-{order.id}<div className="muted">{formatDateTime(order.created_at)}</div></td>
                  <td>{order.supplier_name}</td>
                  <td>{order.items.map((i) => <div key={i.id}>{i.product_name}: {i.received} of {i.qty}</div>)}</td>
                  <td>{money(order.total)}</td>
                  <td><span className="tag">{order.status}</span></td>
                  <td>
                    <div className="table-actions">
                      {order.status !== "cancelled" && <SendWhatsApp kind="order" id={order.id} label="WhatsApp order" />}
                      {["open", "partial"].includes(order.status) && (
                        <Button size="sm" aria-label={`Receive PO-${order.id}`} onClick={() => setReceiving(order)}>Receive</Button>
                      )}
                      {order.status === "open" && (
                        <Button variant="ghost" size="sm" aria-label={`Change PO-${order.id}`} onClick={() => setEditing(order)}>Change</Button>
                      )}
                      {["open", "partial"].includes(order.status) && (
                        <Button variant="ghost" size="sm" aria-label={`Cancel PO-${order.id}`} onClick={() => cancel(order)}>Cancel order</Button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing && <OrderDialog order={editing.id ? editing : null} options={options.data} onClose={() => setEditing(null)} onSaved={() => done("Order saved")} />}
      {receiving && <ReceiveDialog order={receiving} onClose={() => setReceiving(null)} onSaved={() => done("Stock added")} />}
    </>
  );
}

function OrderDialog({ order, options, onClose, onSaved }) {
  const toast = useToast();
  const blank = { product_id: "", qty: "1", cost_price: "" };
  const [supplier, setSupplier] = useState(order?.supplier_id ?? "");
  const [lines, setLines] = useState(order?.items.map((i) => ({ product_id: i.product_id, qty: i.qty, cost_price: i.cost_price })) ?? [blank]);
  const [note, setNote] = useState(order?.note ?? "");
  const [saving, setSaving] = useState(false);
  const [key] = useState(() => crypto.randomUUID());
  const set = (index, change) => setLines((all) => all.map((l, i) => (i === index ? { ...l, ...change } : l)));

  const save = async () => {
    setSaving(true);
    const body = {
      supplier_id: supplier ? Number(supplier) : null,
      note,
      items: lines.filter((l) => l.product_id).map((l) => ({
        product_id: Number(l.product_id), qty: Number(l.qty), cost_price: Number(l.cost_price) || 0,
      })),
    };
    try {
      if (order) await endpoints.updateOrder(order.id, body);
      else await endpoints.createOrder({ ...body, idempotency_key: key });
      onSaved();
    } catch (err) {
      toast.error(err.message);
      setSaving(false);
    }
  };

  return (
    <Modal title={order ? `Change PO-${order.id}` : "New order"} onClose={onClose}>
      <div className="field-group">
        <label htmlFor="order-supplier">Supplier</label>
        <select id="order-supplier" value={supplier} onChange={(event) => setSupplier(event.target.value)}>
          <option value="" />
          {options.suppliers.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </div>
      {lines.map((line, index) => (
        <div className="pay-part" key={index}>
          <div className="field-group">
            <label>Product</label>
            <select aria-label={`Order product ${index + 1}`} value={line.product_id}
              onChange={(event) => {
                const product = options.products.find((p) => String(p.id) === event.target.value);
                set(index, { product_id: event.target.value, cost_price: product?.cost_price ?? "" });
              }}>
              <option value="" />
              {options.products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </div>
          <div className="field-group">
            <label>Quantity</label>
            <input type="number" min="1" aria-label={`Order quantity ${index + 1}`} value={line.qty} onChange={(event) => set(index, { qty: event.target.value })} />
          </div>
          <div className="field-group">
            <label>Unit cost</label>
            <input type="number" min="0" step="0.01" aria-label={`Order cost ${index + 1}`} value={line.cost_price} onChange={(event) => set(index, { cost_price: event.target.value })} />
          </div>
          {lines.length > 1 && (
            <Button variant="ghost" size="sm" aria-label={`Remove line ${index + 1}`} onClick={() => setLines((all) => all.filter((_, i) => i !== index))}>✕</Button>
          )}
        </div>
      ))}
      <Button variant="ghost" size="sm" onClick={() => setLines((all) => [...all, blank])}>+ Add product line</Button>
      <div className="field-group">
        <label htmlFor="order-note">Note</label>
        <input id="order-note" value={note} onChange={(event) => setNote(event.target.value)} />
      </div>
      <div className="modal-actions"><Button loading={saving} onClick={save}>Save order</Button></div>
    </Modal>
  );
}

function ReceiveDialog({ order, onClose, onSaved }) {
  const { money } = useSettings();
  const toast = useToast();
  const left = order.items.filter((i) => i.qty - i.received > 0);
  const [arrived, setArrived] = useState(Object.fromEntries(left.map((i) => [i.id, { qty: i.qty - i.received, cost: i.cost_price }])));
  const [ref, setRef] = useState("");
  const [paid, setPaid] = useState("");
  const [method, setMethod] = useState("cash");
  const [saving, setSaving] = useState(false);
  const [key] = useState(() => crypto.randomUUID());
  const total = left.reduce((sum, i) => sum + (Number(arrived[i.id].qty) || 0) * (Number(arrived[i.id].cost) || 0), 0);
  const set = (id, change) => setArrived((all) => ({ ...all, [id]: { ...all[id], ...change } }));

  const save = async () => {
    setSaving(true);
    try {
      await endpoints.receiveOrder(order.id, {
        ref, paid: paid === "" ? null : Number(paid), method, idempotency_key: key,
        items: left.map((i) => ({ order_item_id: i.id, qty: Number(arrived[i.id].qty) || 0, cost_price: Number(arrived[i.id].cost) })),
      });
      onSaved();
    } catch (err) {
      toast.error(err.message);
      setSaving(false);
    }
  };

  return (
    <Modal title={`Receive PO-${order.id}`} onClose={onClose}>
      <p className="muted">Enter what actually arrived and the prices on the supplier&apos;s invoice.</p>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Product</th><th>Expected</th><th>Arrived</th><th>Unit cost</th></tr></thead>
          <tbody>
            {left.map((line) => (
              <tr key={line.id}>
                <td>{line.product_name}</td>
                <td>{line.qty - line.received}</td>
                <td><input type="number" min="0" style={{ width: 80 }} aria-label={`Arrived ${line.product_name}`} value={arrived[line.id].qty} onChange={(event) => set(line.id, { qty: event.target.value })} /></td>
                <td><input type="number" min="0" step="0.01" style={{ width: 100 }} aria-label={`Invoice cost ${line.product_name}`} value={arrived[line.id].cost} onChange={(event) => set(line.id, { cost: event.target.value })} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p><strong>Invoice total: {money(total)}</strong></p>
      <div className="field-group">
        <label htmlFor="receive-ref">Supplier invoice number</label>
        <input id="receive-ref" value={ref} onChange={(event) => setRef(event.target.value)} />
      </div>
      <div className="field-group">
        <label htmlFor="receive-paid">Paid now (empty means all)</label>
        <input id="receive-paid" type="number" min="0" step="0.01" value={paid} onChange={(event) => setPaid(event.target.value)} />
      </div>
      <div className="field-group">
        <label htmlFor="receive-method">Paid by</label>
        <MethodSelect id="receive-method" value={method} onChange={setMethod} />
      </div>
      <div className="modal-actions"><Button loading={saving} onClick={save}>Add to stock</Button></div>
    </Modal>
  );
}
