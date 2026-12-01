"""Catalog endpoints: products (+ barcode lookup), categories, units."""
from fastapi import APIRouter, Body, Depends, HTTPException

from ..db import get_db
from .. import audit
from ..routers.coreutil import entity_router
from ..routers.deps import current_user, biz_id

router = APIRouter(tags=["catalog"])
products_router = entity_router(
    "products", "products",
    search_cols=["name", "sku", "barcode"],
    writable_cols=["sku", "barcode", "name", "category_id", "unit_id",
                   "cost_price", "sale_price", "tax_percent", "stock_qty",
                   "min_stock", "description"])
router.include_router(products_router)
router.include_router(entity_router(
    "categories", "categories", search_cols=["name"], writable_cols=["name"]))
router.include_router(entity_router(
    "units", "units", search_cols=["name", "short"],
    writable_cols=["name", "short"]))


@router.get("/api/products/lookup/{code}")
def lookup_barcode(code: str, user=Depends(current_user),
                   conn=Depends(get_db)):
    row = conn.execute(
        "SELECT * FROM products WHERE barcode=? AND is_archived=0 "
        "AND business_id=?", (code, biz_id(user))).fetchone()
    if not row:
        row = conn.execute(
            "SELECT * FROM products WHERE sku=? AND is_archived=0 "
            "AND business_id=?", (code, biz_id(user))).fetchone()
    if not row:
        raise HTTPException(404, "No product with that barcode.")
    return dict(row)
