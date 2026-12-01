/** One reading of stock and of payment, used by every screen (the server's rule is dashboard.LOW). */

/** { label, tone } for a product's stock: "Out" at zero or below, "Low" at or under a set minimum, else nothing. */
export function stockState(product) {
  const stock = Number(product.stock_qty) || 0;
  const min = Number(product.min_stock) || 0;
  if (stock <= 0) return { label: "Out", tone: "danger" };
  if (min > 0 && stock <= min) return { label: "Low", tone: "warning" };
  return null;
}

/** { label, tone } for a bill that is not simply paid; "partial" with nothing paid is unpaid. */
export function saleState(sale) {
  if (sale.status === "partial") {
    return { label: Number(sale.paid) > 0 ? "Partly paid" : "Unpaid", tone: "warning" };
  }
  if (sale.status === "voided") return { label: "Cancelled", tone: "danger" };
  if (sale.status === "returned" || sale.returned_for) return { label: "Return", tone: "warning" };
  return null;
}
