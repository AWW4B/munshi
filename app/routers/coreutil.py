"""Tenant-scoped CRUD for protected core entities.

All writes share the same permission, relation, validation, transaction and
audit rules. Stock changes after product creation belong to InventoryService;
balances belong to the customer/supplier ledgers, not editable form fields.
"""
import math

from fastapi import APIRouter, Body, Depends, HTTPException

from ..db import get_db, shop_now, tx
from .. import audit
from ..routers.deps import current_user, biz_id
from ..security import role_of
from ..services.dashboard import LOW
from .. import cfields


def _manager(user):
    if role_of(user) not in ("owner", "manager", "superadmin"):
        raise HTTPException(403, "Manager or owner permission is required.")


def _can_write(table, action, user):
    if action in ("archive", "restore") or table in (
            "products", "categories", "units", "suppliers"):
        _manager(user)
    elif action == "update":
        _manager(user)
    # Cashiers may create customers while serving a walk-in/credit customer.


def _finite(data, fields):
    for field in fields:
        if field not in data or data[field] in (None, ""):
            continue
        try:
            value = float(data[field])
        except (TypeError, ValueError):
            raise HTTPException(400, f"{field.replace('_', ' ').title()} must be numeric.")
        if not math.isfinite(value):
            raise HTTPException(400, f"{field.replace('_', ' ').title()} must be finite.")
        if field in {"cost_price", "sale_price", "tax_percent", "min_stock",
                     "stock_qty", "balance", "credit_limit"} and value < 0:
            raise HTTPException(400, f"{field.replace('_', ' ').title()} cannot be negative.")
        data[field] = value


def _percent(data: dict) -> None:
    if "discount_percent" in data:
        try:
            value = float(data["discount_percent"] or 0)
        except (TypeError, ValueError):
            value = -1
        if not 0 <= value <= 100:
            raise HTTPException(400, "A discount is between 0 and 100 percent.")
        data["discount_percent"] = value


def entity_router(table: str, label: str, search_cols, writable_cols,
                  required_cols=("name",)):
    router = APIRouter(prefix=f"/api/{table}", tags=[label])
    numeric_fields = {"cost_price", "sale_price", "tax_percent", "stock_qty",
                      "min_stock", "balance", "credit_limit"} & set(writable_cols)

    def _own(row, user):
        if (row["business_id"] or 1) != biz_id(user):
            raise HTTPException(404, "Not found")
        return row

    def _serialize(conn, rows, user):
        rows = cfields.merge_cfields(conn, table, rows)
        if role_of(user) == "cashier":
            for row in rows:
                row.pop("cost_price", None)
                row.pop("balance", None)
        return rows

    def _validate_relations(conn, data, user):
        if table != "products":
            return
        for field, related in (("category_id", "categories"), ("unit_id", "units")):
            related_id = data.get(field)
            if related_id in (None, ""):
                continue
            row = conn.execute(
                f"SELECT id FROM {related} WHERE id=? AND business_id=? "
                "AND is_archived=0", (related_id, biz_id(user))).fetchone()
            if not row:
                raise HTTPException(400, f"Selected {related[:-1]} does not exist.")

    def _validate_unique(conn, data, user, record_id=None):
        if table != "products":
            return
        for field in ("barcode", "sku"):
            value = data.get(field)
            if value in (None, ""):
                continue
            sql = f"SELECT id FROM products WHERE {field}=? AND business_id=? AND is_archived=0"
            params = [value, biz_id(user)]
            if record_id is not None:
                sql += " AND id<>?"
                params.append(record_id)
            if conn.execute(sql, params).fetchone():
                raise HTTPException(409, f"That {field.upper()} is already in use.")

    @router.get("")
    def list_items(q: str = "", page: int = 1, page_size: int = 25,
                   archived: int = 0, only: str = "", user=Depends(current_user),
                   conn=Depends(get_db)):
        page = max(page, 1)
        page_size = min(max(page_size, 1), 200)
        where, params = ["t.is_archived=?", "t.business_id=?"], [archived, biz_id(user)]
        if q:
            where.append("(" + " OR ".join(f't."{c}" LIKE ?' for c in search_cols) + ")")
            params += [f"%{q}%"] * len(search_cols)
        owes = table in ("customers", "suppliers") and role_of(user) != "cashier"
        summary, base, base_params = {}, " AND ".join(where), list(params)
        if owes:
            found = conn.execute(f"SELECT COALESCE(SUM(t.balance),0) owed, COUNT(*) owing FROM {table} t "
                                 f"WHERE {base} AND t.balance>0.004", base_params).fetchone()
            summary = {"owed": round(found["owed"], 2), "owing": found["owing"]}
            if only == "owed":
                where.append("t.balance>0.004")
        elif table == "products":
            low = conn.execute(f"SELECT COUNT(*) c FROM products t WHERE {base} AND {LOW}", base_params).fetchone()["c"]
            summary = {"low": low}
            if role_of(user) != "cashier":
                value = conn.execute(f"SELECT COALESCE(SUM(t.stock_qty*t.cost_price),0) v FROM products t WHERE {base}",
                                     base_params).fetchone()["v"]
                summary["stock_cost"] = round(value, 2)
            if only == "low":
                where.append(LOW)
        # the people who owe, or are owed, come first
        order = "t.balance DESC, t.id DESC" if owes else "t.id DESC"
        wsql = " AND ".join(where)
        total = conn.execute(
            f"SELECT COUNT(*) c FROM {table} t WHERE {wsql}", params).fetchone()["c"]
        rows = conn.execute(
            f"SELECT t.* FROM {table} t WHERE {wsql} "
            f"ORDER BY {order} LIMIT ? OFFSET ?",
            (*params, page_size, (page - 1) * page_size)).fetchall()
        rows = _serialize(conn, [dict(r) for r in rows], user)
        return {"items": rows, "total": total, "page": page,
                "page_size": page_size, "summary": summary}

    @router.get("/cfields")
    def get_cfields(user=Depends(current_user), conn=Depends(get_db)):
        return {"fields": [cfields.cfield_dict(f)
                           for f in cfields.cfields_for(conn, table)]}

    @router.get("/{record_id}")
    def get_one(record_id: int, user=Depends(current_user), conn=Depends(get_db)):
        row = conn.execute(
            f"SELECT * FROM {table} WHERE id=? AND business_id=?",
            (record_id, biz_id(user))).fetchone()
        if not row:
            raise HTTPException(404, "Not found")
        return _serialize(conn, [dict(row)], user)[0]

    @router.post("")
    def create(payload: dict = Body(...), user=Depends(current_user),
               conn=Depends(get_db)):
        _can_write(table, "create", user)
        data = {k: payload.get(k) for k in writable_cols if k in payload}
        data.pop("balance", None)  # ledger-derived; never manually editable
        if role_of(user) == "cashier":
            data.pop("credit_limit", None)  # a manager or the owner sets how much someone may owe
            data.pop("discount_percent", None)  # and what discount they get
        for col in required_cols:
            if not str(data.get(col) or "").strip():
                raise HTTPException(400, f"'{col.replace('_', ' ')}' is required.")
        _finite(data, numeric_fields)
        _percent(data)
        _validate_relations(conn, data, user)
        _validate_unique(conn, data, user)
        cvals = payload.get("custom") or {}
        cfields.unique_cfield_check(conn, table, cvals)
        opening_stock = data.get("stock_qty", 0) if table == "products" else 0
        with tx(conn):
            cols, params = list(data.keys()), list(data.values())
            cols += ["business_id", "created_at", "updated_at"]
            params += [biz_id(user), shop_now(), shop_now()]
            ph = ",".join("?" * len(cols))
            collist = ",".join(f'"{c}"' for c in cols)
            cur = conn.execute(f"INSERT INTO {table}({collist}) VALUES({ph})", params)
            rid = cur.lastrowid
            if table == "products" and opening_stock:
                conn.execute(
                    "INSERT INTO stock_movements(product_id, qty, reason, ref_table, "
                    "ref_id, user_id, created_at) VALUES(?,?,?,?,?,?,?)",
                    (rid, opening_stock, "opening", "products", rid,
                     user["id"], shop_now()))
            if cvals:
                cfields.save_cfield_values(conn, table, rid, cvals, user["id"])
            audit.log_record_change(conn, user["id"], "create", table, rid,
                                    None, data, business_id=biz_id(user))
        row = conn.execute(
            f"SELECT * FROM {table} WHERE id=? AND business_id=?",
            (rid, biz_id(user))).fetchone()
        return _serialize(conn, [dict(row)], user)[0]

    @router.put("/{record_id}")
    def update(record_id: int, payload: dict = Body(...),
               user=Depends(current_user), conn=Depends(get_db)):
        _can_write(table, "update", user)
        old = conn.execute(
            f"SELECT * FROM {table} WHERE id=? AND business_id=?",
            (record_id, biz_id(user))).fetchone()
        if not old:
            raise HTTPException(404, "Not found")
        data = {k: payload.get(k) for k in writable_cols if k in payload}
        data.pop("balance", None)
        data.pop("stock_qty", None)  # use /api/stock/adjust for an auditable delta
        for col in required_cols:
            if col in data and not str(data.get(col) or "").strip():
                raise HTTPException(400, f"'{col.replace('_', ' ')}' is required.")
        _finite(data, numeric_fields)
        _percent(data)
        if role_of(user) == "cashier":
            data.pop("credit_limit", None)
            data.pop("discount_percent", None)
        _validate_relations(conn, data, user)
        _validate_unique(conn, data, user, record_id)
        cvals = payload.get("custom") or {}
        cfields.unique_cfield_check(conn, table, cvals)
        with tx(conn):
            if data:
                sets = ",".join(f'"{c}"=?' for c in data)
                conn.execute(
                    f"UPDATE {table} SET {sets}, updated_at=? "
                    "WHERE id=? AND business_id=?",
                    (*data.values(), shop_now(), record_id, biz_id(user)))
            if cvals:
                cfields.save_cfield_values(conn, table, record_id, cvals, user["id"])
            audit.log_record_change(conn, user["id"], "update", table, record_id,
                                    dict(old), {**dict(old), **data},
                                    business_id=biz_id(user))
        row = conn.execute(
            f"SELECT * FROM {table} WHERE id=? AND business_id=?",
            (record_id, biz_id(user))).fetchone()
        return _serialize(conn, [dict(row)], user)[0]

    @router.post("/{record_id}/archive")
    def archive(record_id: int, user=Depends(current_user), conn=Depends(get_db)):
        _can_write(table, "archive", user)
        row = conn.execute(
            f"SELECT * FROM {table} WHERE id=? AND business_id=?",
            (record_id, biz_id(user))).fetchone()
        if not row:
            raise HTTPException(404, "Not found")
        with tx(conn):
            conn.execute(
                f"UPDATE {table} SET is_archived=1, updated_at=? "
                "WHERE id=? AND business_id=?",
                (shop_now(), record_id, biz_id(user)))
            audit.log(conn, user["id"], "archive", table, record_id,
                      {"name": row["name"]}, business_id=biz_id(user))
        return {"ok": True}

    @router.post("/{record_id}/restore")
    def restore(record_id: int, user=Depends(current_user), conn=Depends(get_db)):
        _can_write(table, "restore", user)
        row = conn.execute(
            f"SELECT * FROM {table} WHERE id=? AND business_id=?",
            (record_id, biz_id(user))).fetchone()
        if not row:
            raise HTTPException(404, "Not found")
        with tx(conn):
            conn.execute(
                f"UPDATE {table} SET is_archived=0, updated_at=? "
                "WHERE id=? AND business_id=?",
                (shop_now(), record_id, biz_id(user)))
            audit.log(conn, user["id"], "restore", table, record_id, {},
                      business_id=biz_id(user))
        return {"ok": True}

    return router
