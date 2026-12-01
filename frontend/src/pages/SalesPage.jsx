import { useNavigate } from "react-router-dom";
import { useRef, useState } from "react";
import { endpoints } from "../api/endpoints";
import { useResource, useDebouncedValue } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { useToast } from "../context/ToastContext";
import { useConfirm } from "../context/ConfirmContext";
import { Spinner, ErrorBanner, EmptyState } from "../components/ui/Feedback";
import { Modal } from "../components/ui/Modal";
import { Button } from "../components/ui/Button";
import { ReceiptDialog } from "./pos/ReceiptDialog";
import { formatDateTime, formatCell } from "../lib/format";

export default function SalesPage() {
  const { money } = useSettings();
  const toast = useToast();
  const confirm = useConfirm();
  const [detailId, setDetailId] = useState(null);
  const [printingSaleId, setPrintingSaleId] = useState(null);
  const [filter, setFilter] = useState({ q: "", date_from: "", date_to: "" });
  const [page, setPage] = useState(1);
  const q = useDebouncedValue(filter.q.trim(), 250);
  const { data, loading, error, refetch } = useResource(
    (signal) => endpoints.listSales({ ...filter, q, page, page_size: 25 }, { signal }),
    [q, filter.date_from, filter.date_to, page],
  );
  const narrow = (key) => (event) => { setPage(1); setFilter((f) => ({ ...f, [key]: event.target.value })); };
  const filtering = Object.values(filter).some(Boolean);
  const payment = useRef(null); // the key of the payment being sent: a retry must not pay twice
  const returnKey = useRef(null);
  const {
    data: detail,
    loading: detailLoading,
    error: detailError,
    refetch: refetchDetail,
  } = useResource(
    (signal) => endpoints.getSale(detailId, { signal }),
    [detailId],
    { enabled: Boolean(detailId) },
  );

  const handleVoid = async () => {
    if (!(await confirm({
      title: "Void this sale?",
      message: "Stock will be returned and the sale marked voided. Money collected for it is recorded as handed back.",
      confirmLabel: "Void sale",
      danger: true,
    }))) return;
    try {
      await endpoints.voidSale(detailId);
      toast.success("Sale voided");
      await Promise.all([refetch(), refetchDetail()]);
    } catch (err) {
      toast.error(err.message);
    }
  };

  const [returning, setReturning] = useState(false);
  const [returnQty, setReturnQty] = useState({});
  const [damaged, setDamaged] = useState(false);
  const navigate = useNavigate();
  const [payBalance, setPayBalance] = useState("");

  const handleReturn = async (exchange) => {
    const chosen = (detail?.items ?? [])
      .filter((item) => (returnQty[item.id] ?? 0) > 0)
      .map((item) => ({ sale_item_id: item.id, qty: returnQty[item.id] }));
    if (!chosen.length) {
      toast.error("Enter a quantity to return on at least one line.");
      return;
    }
    if (!(await confirm({
      title: "Return items?",
      message: damaged ? "A refund is recorded. The damaged goods are not put back in stock."
        : "A refund of the selected lines will be recorded and stock restored.",
      confirmLabel: "Record return",
      danger: true,
    }))) return;
    try {
      // the same return sent twice (lost reply) is recorded once
      const signature = JSON.stringify([detailId, chosen, damaged]);
      if (returnKey.current?.signature !== signature) returnKey.current = { signature, key: crypto.randomUUID() };
      await endpoints.returnSale(detailId, { items: chosen, restock: !damaged, idempotency_key: returnKey.current.key });
      returnKey.current = null;
      toast.success("Return recorded");
      setReturning(false);
      setReturnQty({});
      setDamaged(false);
      // an exchange is this return followed by a new sale of the goods taken instead
      if (exchange === true) return navigate("/pos");
      await Promise.all([refetch(), refetchDetail()]);
    } catch (err) {
      toast.error(err.message);
    }
  };

  const handlePayBalance = async () => {
    const amount = Number(payBalance);
    if (!amount || amount <= 0) {
      toast.error("Enter the payment amount.");
      return;
    }
    try {
      const what = `${detailId}:${amount}`;
      if (payment.current?.what !== what) payment.current = { what, key: crypto.randomUUID() };
      await endpoints.addSalePayment(detailId, { amount, method: "cash", idempotency_key: payment.current.key });
      payment.current = null;
      toast.success("Payment recorded");
      setPayBalance("");
      await Promise.all([refetch(), refetchDetail()]);
    } catch (err) {
      toast.error(err.message);
    }
  };

  const visibleDetail = detail?.id === detailId ? detail : null;
  const openDetail = (id) => {
    setReturning(false);
    setReturnQty({});
    setPayBalance("");
    setDetailId(id);
  };
  const closeDetail = () => {
    setDetailId(null);
    setReturning(false);
    setReturnQty({});
    setPayBalance("");
  };

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / 25));

  const sales = data?.items ?? [];

  return (
    <>
      <h2>Sales</h2>
      <div className="filters">
        <label>Receipt or customer<input type="search" value={filter.q} onChange={narrow("q")} /></label>
        <label>From<input type="date" value={filter.date_from} onChange={narrow("date_from")} /></label>
        <label>To<input type="date" value={filter.date_to} onChange={narrow("date_to")} /></label>
      </div>
      {sales.length === 0 ? (
        <EmptyState icon="🧾" title={filtering ? "No sales match" : "No sales yet"}
          hint={filtering ? "Change the search or the dates." : "Completed sales appear here."} />
      ) : (
        <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr><th>Receipt</th><th>Date</th><th>Customer</th><th>Total</th><th>Status</th></tr>
          </thead>
          <tbody>
            {sales.map((sale) => (
              <tr key={sale.id} className="row-click" onClick={() => openDetail(sale.id)}>
                <td>{sale.receipt_no}</td>
                <td>{formatDateTime(sale.created_at)}</td>
                <td>{sale.customer_name || sale.customer || "Walk-in"}</td>
                <td>{money(sale.total)}</td>
                <td>
                  <span className={`tag ${sale.status === "voided" ? "tag--danger" : "tag--ok"}`}>
                    {sale.status}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
      {pages > 1 && (
        <div className="pager">
          <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Newer</Button>
          <span role="status">Page {page} of {pages} ({data.total} sales)</span>
          <Button variant="ghost" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Older</Button>
        </div>
      )}

      {detailId && (detailLoading || detailError) && (
        <Modal title={`Sale #${detailId}`} onClose={closeDetail}>
          {detailLoading ? <Spinner /> : <ErrorBanner error={detailError} onRetry={refetchDetail} />}
        </Modal>
      )}

      {detailId && visibleDetail && !detailLoading && !detailError && (
        <Modal title={`Sale ${detail.receipt_no}`} onClose={closeDetail}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Item</th><th>Qty</th><th>Price</th><th>Total</th>
                {returning && <th>Return qty</th>}
              </tr>
            </thead>
            <tbody>
              {(detail.items ?? []).map((item, index) => (
                <tr key={index}>
                  <td>{item.name_snapshot}</td>
                  <td>{item.qty}</td>
                  <td>{money(item.unit_price)}</td>
                  <td>{money(item.total)}</td>
                  {returning && (
                    <td>
                      <input
                        type="number"
                        min="0"
                        max={item.qty}
                        step="1"
                        style={{ width: 80 }}
                        value={returnQty[item.id] ?? ""}
                        onChange={(event) =>
                          setReturnQty((q) => ({
                            ...q,
                            [item.id]: Math.min(Number(event.target.value || 0), item.qty),
                          }))}
                      />
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted">
            Customer: {detail.customer_name || "Walk-in"} · Cashier: {formatCell(detail.cashier)}
          </p>
          <p>
            <strong>Total:</strong> {money(detail.total)} · <strong>Paid:</strong> {money(detail.paid)} ·{" "}
            <strong>Change:</strong> {money(detail.change_due)}
          </p>
          {detail.status === "partial" && detail.balance > 0 && (
            <div className="field-group">
              <label>Record a payment against the balance ({money(detail.balance)})</label>
              <div className="row">
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={payBalance}
                  onChange={(event) => setPayBalance(event.target.value)}
                  placeholder="Amount"
                />
                <Button onClick={handlePayBalance}>Add payment</Button>
              </div>
            </div>
          )}
          {returning && (
            <label className="check-row">
              <input type="checkbox" checked={damaged} onChange={(event) => setDamaged(event.target.checked)} />
              <span>The goods are damaged: do not put them back in stock</span>
            </label>
          )}
          <div className="modal-actions">
            <Button variant="ghost" onClick={() => setPrintingSaleId(detail.id)}>
              Print receipt
            </Button>
            {["completed", "partial"].includes(detail.status) && (
              <Button variant="ghost" onClick={() => setReturning(!returning)}>
                {returning ? "Cancel return" : "Return items"}
              </Button>
            )}
            {returning && (
              <>
                <Button variant="ghost" onClick={() => handleReturn(true)}>Return and exchange</Button>
                <Button variant="danger" onClick={() => handleReturn()}>Record return</Button>
              </>
            )}
            {detail.status !== "voided" && !returning && (
              <Button variant="danger" onClick={handleVoid}>Void sale</Button>
            )}
          </div>
        </Modal>
      )}

      {printingSaleId && (
        <ReceiptDialog saleId={printingSaleId} onClose={() => setPrintingSaleId(null)} />
      )}
    </>
  );
}
