import { useEffect, useRef } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useSettings } from "../../context/SettingsContext";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { useToast } from "../../context/ToastContext";
import { SendWhatsApp } from "../../components/ui/SendWhatsApp";

/**
 * Shows a completed sale and sends it to the printer using a hidden
 * print-only DOM node (see `#print-root` in global.css).
 */
export function ReceiptDialog({ saleId, onClose }) {
  const { settings, money } = useSettings();
  const toast = useToast();
  const printRef = useRef(null);
  const { data: sale, error } = useResource(() => endpoints.getSale(saleId), [saleId]);

  useEffect(() => {
    if (sale) {
      // Give the browser a tick to paint the receipt before printing.
      const timer = setTimeout(() => window.print(), 150);
      return () => clearTimeout(timer);
    }
  }, [sale]);

  if (error) {
    toast.error(error.message);
    return null;
  }
  if (!sale) return null;

  return (
    <Modal title={`Sale ${sale.receipt_no}`} onClose={onClose}>
      <div ref={printRef} className="receipt">
        <div className="receipt__header">
          <strong>{settings?.shop_name}</strong>
          <div>{sale.receipt_no}</div>
        </div>
        <div className="receipt__lines">
          {(sale.items ?? []).map((item, index) => (
            <div key={index} className="receipt__line">
              {item.name_snapshot}
              <span className="muted">
                {" "}{item.qty} × {money(item.unit_price)} = {money(item.total)}
              </span>
            </div>
          ))}
        </div>
        <div className="receipt__totals">
          <div>Subtotal: {money(sale.subtotal)}</div>
          <div>Discount: {money(sale.discount)}</div>
          <div>Tax: {money(sale.tax)}</div>
          <div><strong>Total: {money(sale.total)}</strong></div>
          <div>
            Paid ({(sale.payments ?? []).map((p) => p.method).join(", ")}): {money(sale.paid)}
          </div>
          <div>Change: {money(sale.change_due)}</div>
        </div>
        {sale.customer_name && <div>Customer: {sale.customer_name}</div>}
        <div className="receipt__footer">{settings?.receipt_footer}</div>
      </div>
      <SendWhatsApp kind="receipt" id={saleId} label="Send receipt on WhatsApp" />
      <div className="modal-actions">
        <Button variant="ghost" onClick={onClose}>Close</Button>
        <Button onClick={() => window.print()}>Print again</Button>
      </div>
    </Modal>
  );
}
