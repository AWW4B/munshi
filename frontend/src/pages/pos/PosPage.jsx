import { useCallback, useMemo, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { Spinner, ErrorBanner } from "../../components/ui/Feedback";
import { ProductGrid } from "./ProductGrid";
import { CartPanel } from "./CartPanel";
import { CheckoutDialog } from "./CheckoutDialog";
import { ReceiptDialog } from "./ReceiptDialog";

/** All pages: a product that is not loaded cannot be found or scanned. */
async function everyProduct() {
  const items = [];
  for (let page = 1; ; page += 1) {
    const reply = await endpoints.listEntity("products", { page, page_size: 200 });
    items.push(...(reply.items ?? []));
    if ((reply.items ?? []).length < 200 || items.length >= (reply.total ?? 0)) return { items };
  }
}

/**
 * Point-of-sale screen: browse/scan products, build a cart, take payment
 * and print a receipt. Cart state is intentionally local — a sale only
 * exists once payment completes.
 */
export default function PosPage() {
  const [cart, setCart] = useState([]);
  const [checkout, setCheckout] = useState(null);
  const [completedSaleId, setCompletedSaleId] = useState(null);

  const productsQuery = useResource(() => everyProduct(), []);
  const categoriesQuery = useResource(
    () => endpoints.listCategories({ page_size: 200 }),
    [],
  );
  const customersQuery = useResource(
    () => endpoints.listEntity("customers", { page_size: 200 }),
    [],
  );
  const saleFieldsQuery = useResource(() => endpoints.saleFields(), []);

  const products = productsQuery.data?.items ?? [];
  const categories = categoriesQuery.data?.items ?? [];
  const customers = customersQuery.data?.items ?? [];
  const saleFields = saleFieldsQuery.data?.fields ?? [];

  const loading =
    productsQuery.loading || categoriesQuery.loading || customersQuery.loading;
  const error = productsQuery.error ?? categoriesQuery.error ?? customersQuery.error;

  const addToCart = useCallback((product) => {
    setCart((current) => {
      const existing = current.find((line) => line.productId === product.id);
      if (existing) {
        return current.map((line) =>
          line.productId === product.id
            ? { ...line, qty: line.qty + 1 }
            : line,
        );
      }
      return [
        ...current,
        {
          productId: product.id,
          name: product.name,
          price: product.sale_price,
          taxPercent: product.tax_percent ?? 0,
          qty: 1,
        },
      ];
    });
  }, []);

  const updateQty = useCallback((productId, qty) => {
    setCart((current) =>
      current.map((line) =>
        line.productId === productId
          ? { ...line, qty: Math.max(1, Number(qty) || 1) }
          : line,
      ),
    );
  }, []);

  const removeLine = useCallback((productId) => {
    setCart((current) => current.filter((line) => line.productId !== productId));
  }, []);

  const totals = useMemo(() => {
    const subtotal = cart.reduce((sum, line) => sum + line.qty * line.price, 0);
    const tax = cart.reduce(
      (sum, line) => sum + (line.qty * line.price * line.taxPercent) / 100,
      0,
    );
    return { subtotal, tax };
  }, [cart]);

  const handleSaleCompleted = (sale) => {
    setCart([]);
    setCheckout(null);
    setCompletedSaleId(sale.id);
  };

  if (loading) return <Spinner label="Loading sale screen…" />;
  if (error) return <ErrorBanner error={error} onRetry={productsQuery.refetch} />;

  return (
    <>
      <h2>Sale <span className="muted page-subtitle">— scan a barcode or tap a product</span></h2>
      <div className="pos-layout">
        <ProductGrid
          products={products}
          categories={categories}
          onSelect={addToCart}
        />
        <CartPanel
          cart={cart}
          customers={customers}
          saleFields={saleFields}
          totals={totals}
          onUpdateQty={updateQty}
          onRemoveLine={removeLine}
          onCheckout={(payload) => setCheckout(payload)}
        />
      </div>

      {checkout && (
        <CheckoutDialog
          cart={cart}
          totals={totals}
          checkout={checkout}
          onClose={() => setCheckout(null)}
          onCompleted={handleSaleCompleted}
        />
      )}
      {completedSaleId && (
        <ReceiptDialog
          saleId={completedSaleId}
          onClose={() => setCompletedSaleId(null)}
        />
      )}
    </>
  );
}
