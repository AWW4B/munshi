import { useNavigate } from "react-router-dom";
import { Fragment, useRef, useState } from "react";
import { endpoints } from "../api/endpoints";
import { useResource, useDebouncedValue } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { useToast } from "../context/ToastContext";
import { useConfirm } from "../context/ConfirmContext";
import { Spinner, ErrorBanner, EmptyState } from "../components/ui/Feedback";
import { Modal } from "../components/ui/Modal";
import { Button } from "../components/ui/Button";
import { RangeChips, rangeDates } from "../components/ui/RangeChips";
import { ReceiptDialog } from "./pos/ReceiptDialog";
import { count, formatCell, formatDay, formatTime } from "../lib/format";
import { saleState } from "../lib/status";

const due = (sale) => Number(sale.balance ?? (sale.status === "partial" ? sale.total - sale.paid : 0)) || 0;

export default function SalesPage() {
  const { money } = useSettings();
  const toast = useToast();
  const confirm = useConfirm();
  const [detailId, setDetailId] = useState(null);
  const [printingSaleId, setPrintingSaleId] = useState(null);
  const [filter, setFilter] = useState(() => {
    const [date_from, date_to] = rangeDates("week");
    return { q: "", range: "week", date_from, date_to };
  });
  const [page, setPage] = useState(1);
  const q = useDebouncedValue(filter.q.trim(), 250);
  // a search looks through every date: the receipt being asked for may be old
  const dates = q ? { date_from: "", date_to: "" } : { date_from: filter.date_from, date_to: filter.date_to };
  const { data, loading, error, refetch } = useResource(
    (signal) => endpoints.listSales({ q, ...dates, page, page_size: 25 }, { signal }),
    [q, dates.date_from, dates.date_to, page],
  );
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
      title: "Cancel this sale?",
      message: "Stock will be returned and the sale marked cancelled. Money collected for it is recorded as handed back.",
      confirmLabel: "Cancel sale",
      danger: true,
    }))) return;
    try {
      await endpoints.voidSale(detailId);
      toast.success("Sale cancelled");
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
  const totals = data?.totals;
  // newest first, so each day is one run of rows
  const days = [];
  sales.forEach((sale) => {
    const day = String(sale.created_at).slice(0, 10);
    if (days.at(-1)?.day !== day) days.push({ day, sales: [] });
    days.at(-1).sales.push(sale);
  });

  return (
    <>
      <div className="page-head">
        <div>
          <h2>Past sales</h2>
          {totals && (
            <div className="page-head__sub">
              {count(data.total, "bill")} · {money(totals.sales)}
              {totals.unpaid > 0 && <span className="warn-text"> · {money(totals.unpaid)} unpaid</span>}
            </div>
          )}
        </div>
      </div>
      <div className="range">
        <label>Receipt or customer<input type="search" value={filter.q}
          onChange={(e) => { setPage(1); setFilter((f) => ({ ...f, q: e.target.value })); }} /></label>
        <RangeChips options={["today", "yesterday", "week", "all", "custom"]} value={filter.range}
          from={filter.date_from} to={filter.date_to}
          onChange={(range, date_from, date_to) => { setPage(1); setFilter((f) => ({ ...f, range, date_from, date_to })); }} />
      </div>
      {sales.length === 0 ? (
        <EmptyState title={q ? "No sales match" : "No sales in these dates"}
          hint={q ? "Change the search." : "Choose All to see older bills."} />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Receipt</th><th>Time</th><th>Customer</th><th className="num">Total</th><th className="num">Still due</th></tr>
            </thead>
            <tbody>
              {days.map(({ day, sales: rows }) => (
                <Fragment key={day}>
                  <tr className="group-row">
                    <td colSpan="5">{formatDay(day)} · {count(rows.length, "bill")} · {money(rows.reduce(
                      (sum, s) => sum + (s.status === "voided" ? 0 : Number(s.total)), 0))}</td>
                  </tr>
                  {rows.map((sale) => {
                    const state = saleState(sale);
                    return (
                      <tr key={sale.id} className="row-click" onClick={() => openDetail(sale.id)}>
                        <td>
                          <button type="button" className="row-link">{sale.receipt_no}</button>
                          {state && <span className={`cell-sub ${state.tone === "danger" ? "bad-text" : "warn-text"}`}>{state.label}</span>}
                        </td>
                        <td>{formatTime(sale.created_at)}</td>
                        <td>{sale.customer_name || sale.customer || "Walk-in"}</td>
                        <td className="num">{money(sale.total)}</td>
                        <td className="num">{due(sale) > 0 ? <span className="warn-text">{money(due(sale))}</span> : ""}</td>
                      </tr>
                    );
                  })}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <div className="pager">
          <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Newer</Button>
          <span role="status">Page {page} of {pages} ({data.total} bills)</span>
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
          <p className="muted">
            {formatDay(detail.created_at)}, {formatTime(detail.created_at)} · {detail.customer_name || "Walk-in"} ·
            {" "}Cashier: {formatCell(detail.cashier)}
          </p>
          <table className="data-table">
            <thead>
              <tr>
                <th>Item</th><th className="num">Qty</th><th className="num">Price</th><th className="num">Total</th>
                {returning && <th>Return qty</th>}
              </tr>
            </thead>
            <tbody>
              {(detail.items ?? []).map((item, index) => (
                <tr key={index}>
                  <td>{item.name_snapshot}</td>
                  <td className="num">{item.qty}</td>
                  <td className="num">{money(item.unit_price)}</td>
                  <td className="num">{money(item.total)}</td>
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
          <dl className="statement">
            <div className="total"><dt>Total</dt><dd>{money(detail.total)}</dd></div>
            <div><dt>Paid</dt><dd>{money(detail.paid)}</dd></div>
            {detail.change_due > 0 && <div><dt>Change</dt><dd>{money(detail.change_due)}</dd></div>}
            {detail.balance > 0 && <div className="warn-text"><dt>Still due</dt><dd>{money(detail.balance)}</dd></div>}
          </dl>
          {detail.status === "partial" && detail.balance > 0 && (
            <div className="field-group">
              <label>Take a payment ({money(detail.balance)} due)</label>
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
              <Button variant="danger" onClick={handleVoid}>Cancel sale</Button>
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
