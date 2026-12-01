import { useMemo, useState } from "react";
import { useSettings } from "../../context/SettingsContext";
import { stockState } from "../../lib/status";

/** Product tiles with search on top: a scan or Enter adds the item at once. */
export function ProductGrid({ products, categories, onSelect }) {
  const { money } = useSettings();
  const [query, setQuery] = useState("");
  const [categoryId, setCategoryId] = useState("");

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return products.filter((product) => {
      const matchesCategory = !categoryId || String(product.category_id) === categoryId;
      const matchesQuery =
        !needle ||
        (product.name ?? "").toLowerCase().includes(needle) ||
        (product.barcode ?? "").includes(needle) ||
        (product.sku ?? "").includes(needle);
      return matchesCategory && matchesQuery;
    });
  }, [products, query, categoryId]);

  const handleKeyDown = (event) => {
    if (event.key !== "Enter") return;
    const code = query.trim();
    if (!code) return;
    // an exact code wins; otherwise the first match on screen
    const found = products.find((product) => product.barcode === code || product.sku === code) ?? visible[0];
    if (found) {
      onSelect(found);
      setQuery("");
    }
  };

  return (
    <section className="pos-products">
      <input
        className="pos-search"
        autoFocus
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        onKeyDown={handleKeyDown}
        placeholder="Scan or type a product, then Enter"
        aria-label="Search or scan product"
      />
      {categories.length > 0 && (
        <div className="chips pos-categories" role="group" aria-label="Category">
          {[{ id: "", name: "All" }, ...categories].map((category) => (
            <button key={category.id} type="button" aria-pressed={categoryId === String(category.id)}
              onClick={() => setCategoryId(String(category.id))}>
              {category.name}
            </button>
          ))}
        </div>
      )}

      <div className="product-grid">
        {/* tiles are capped for slow computers; searching covers every product */}
        {visible.slice(0, 120).map((product) => {
          const state = stockState(product);
          return (
            <button
              key={product.id}
              type="button"
              className={`product-tile${state?.label === "Out" ? " product-tile--out" : ""}`}
              onClick={() => onSelect(product)}
            >
              <span className="product-tile__name">{product.name}</span>
              <span className="product-tile__foot">
                <span className="product-tile__price">{money(product.sale_price)}</span>
                {/* the count matters only when it limits the sale */}
                {state && (
                  <span className={`small ${state.label === "Out" ? "bad-text" : "warn-text"}`}>
                    {state.label === "Out" ? "Out of stock" : `${product.stock_qty} left`}
                  </span>
                )}
              </span>
            </button>
          );
        })}
        {visible.length === 0 && <p className="muted">No products found.</p>}
        {visible.length > 120 && (
          <p className="muted">Showing 120 of {visible.length}. Search or scan to find the rest.</p>
        )}
      </div>
    </section>
  );
}
