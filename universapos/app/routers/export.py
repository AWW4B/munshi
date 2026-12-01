"""The Owner's own records as spreadsheet files. Nothing leaves this computer by itself."""
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Response

from .. import audit
from ..db import get_db
from .deps import biz_id, owner_only
from .records import _spreadsheet_safe

router = APIRouter(prefix="/api/export", tags=["export"])

# name -> (columns, FROM ... WHERE the business matches ... ORDER BY)
KINDS = {
    "products": ("t.id, t.name, t.sku, t.barcode, c.name AS category, t.cost_price, t.sale_price, t.tax_percent, "
                 "t.stock_qty, t.min_stock, t.is_archived",
                 "products t LEFT JOIN categories c ON c.id=t.category_id WHERE t.business_id=? ORDER BY t.id"),
    "customers": ("t.id, t.name, t.phone, t.email, t.address, t.balance, t.credit_limit, t.is_archived",
                  "customers t WHERE t.business_id=? ORDER BY t.id"),
    "suppliers": ("t.id, t.name, t.phone, t.email, t.address, t.balance, t.is_archived",
                  "suppliers t WHERE t.business_id=? ORDER BY t.id"),
    "sales": ("t.id, t.receipt_no, t.created_at, c.name AS customer, t.subtotal, t.discount, t.tax, t.total, "
              "t.paid, t.change_due, t.status, t.returned_for",
              "sales t LEFT JOIN customers c ON c.id=t.customer_id WHERE t.business_id=? ORDER BY t.id"),
    "sale-lines": ("s.receipt_no, s.created_at, t.name_snapshot AS product, t.qty, t.unit_price, t.discount, t.tax, t.total",
                   "sale_items t JOIN sales s ON s.id=t.sale_id WHERE s.business_id=? ORDER BY t.id"),
    "payments": ("t.id, t.created_at, s.receipt_no, t.method, t.amount, t.reference",
                 "payments t LEFT JOIN sales s ON s.id=t.sale_id "
                 "WHERE COALESCE(t.business_id, s.business_id)=? ORDER BY t.id"),
    "purchases": ("t.id, t.created_at, p.name AS supplier, t.ref, t.total, t.paid, t.note",
                  "purchases t LEFT JOIN suppliers p ON p.id=t.supplier_id WHERE t.business_id=? ORDER BY t.id"),
    "expenses": ("t.id, t.created_at, t.category, t.amount, t.method, t.paid_to, t.note, t.reverses_id",
                 "expenses t WHERE t.business_id=? ORDER BY t.id"),
    "income": ("t.id, t.created_at, t.source, t.amount, t.method, t.note, t.reverses_id",
               "other_income t WHERE t.business_id=? ORDER BY t.id"),
    "stock-movements": ("t.id, t.created_at, p.name AS product, t.qty, t.reason",
                        "stock_movements t JOIN products p ON p.id=t.product_id WHERE p.business_id=? ORDER BY t.id"),
}


@router.get("/{kind}.csv")
def export(kind: str, user=Depends(owner_only), conn=Depends(get_db)):
    if kind not in KINDS:
        raise HTTPException(404, "Nothing to export by that name.")
    columns, source = KINDS[kind]
    names = [c.split(" AS ")[-1].strip().split(".")[-1] for c in columns.split(", ")]
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(names)
    for row in conn.execute(f"SELECT {columns} FROM {source}", (biz_id(user),)):
        writer.writerow([_spreadsheet_safe("" if row[n] is None else row[n]) for n in names])
    audit.log(conn, user["id"], "export", kind, None, {}, business_id=biz_id(user))
    # the byte-order mark makes Excel read Urdu names correctly
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{kind}.csv"'})
