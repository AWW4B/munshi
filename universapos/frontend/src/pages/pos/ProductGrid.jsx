import { useMemo, useState } from "react";

/** Filterable product tiles; barcode/SKU scan lands here via the search box. */
export function ProductGrid({ products, categories, onSelect }) {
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
    const exact = products.find(
      (product) => product.barcode === code || product.sku === code,
    );
    if (exact) {
      onSelect(exact);
      setQuery("");
    }
  };

  return (
    <section className="pos-products">
      <div className="row">
        <input
          className="grow"
          autoFocus
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Search name or scan barcode…"
          aria-label="Search or scan product"
        />
        <select
          value={categoryId}
          onChange={(event) => setCategoryId(event.target.value)}
          aria-label="Filter by category"
        >
          <option value="">All categories</option>
          {categories.map((category) => (
            <option key={category.id} value={category.id}>{category.name}</option>
          ))}
        </select>
      </div>

      <div className="product-grid">
        {/* tiles are capped for slow computers; searching covers every product */}
        {visible.slice(0, 120).map((product) => (
          <button
            key={product.id}
            className="product-tile"
            onClick={() => onSelect(product)}
          >
            <span className="product-tile__name">{product.name}</span>
            <span className="product-tile__price">
              {Number(product.sale_price).toLocaleString()}
            </span>
            <span className="product-tile__stock muted">stock: {product.stock_qty}</span>
          </button>
        ))}
        {visible.length === 0 && <p className="muted">No products found.</p>}
        {visible.length > 120 && (
          <p className="muted">Showing 120 of {visible.length}. Search or scan to find the rest.</p>
        )}
      </div>
    </section>
  );
}
