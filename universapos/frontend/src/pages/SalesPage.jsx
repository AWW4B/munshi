import { useState } from "react";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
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
  const { data, loading, error, refetch } = useResource(
    (signal) => endpoints.listSales({ page_size: 50 }, { signal }),
    [],
  );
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
      message: "Stock will be returned and the sale marked voided.",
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
  const [payBalance, setPayBalance] = useState("");

  const handleReturn = async () => {
    const chosen = (detail?.items ?? [])
      .filter((item) => (returnQty[item.id] ?? 0) > 0)
      .map((item) => ({ sale_item_id: item.id, qty: returnQty[item.id] }));
    if (!chosen.length) {
      toast.error("Enter a quantity to return on at least one line.");
      return;
    }
    if (!(await confirm({
      title: "Return items?",
      message: `A refund of the selected lines will be recorded and stock restored.`,
      confirmLabel: "Record return",
      danger: true,
    }))) return;
    try {
      await endpoints.returnSale(detailId, { items: chosen, restock: true });
      toast.success("Return recorded");
      setReturning(false);
      setReturnQty({});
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
      await endpoints.addSalePayment(detailId, { amount, method: "cash" });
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

  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const sales = data?.items ?? [];

  return (
    <>
      <h2>Sales</h2>
      {sales.length === 0 ? (
        <EmptyState icon="🧾" title="No sales yet" hint="Completed sales appear here." />
      ) : (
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
          {detail.status === "partial" && detail.total > detail.paid && (
            <div className="field-group">
              <label>Record a payment against the balance ({money(detail.total - detail.paid)})</label>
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
          <div className="modal-actions">
            <Button variant="ghost" onClick={() => setPrintingSaleId(detail.id)}>
              Print receipt
            </Button>
            {detail.status === "completed" && (
              <Button variant="ghost" onClick={() => setReturning(!returning)}>
                {returning ? "Cancel return" : "Return items"}
              </Button>
            )}
            {returning && (
              <Button variant="danger" onClick={handleReturn}>Record return</Button>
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
