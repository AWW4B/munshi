"""Settings, backups, audit log, dashboard, global search, recycle bin."""
import json

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import FileResponse

from ..db import get_db, get_setting, shop_now, BACKUP_DIR, set_setting
from .. import audit
from ..security import role_of
from .backup import (create_backup, restore_backup, rolling_daily_backup,
                     safe_backup_path)
from ..routers.deps import (current_user, owner_only, super_only, backup_admin, biz_id,
                            is_secret_key, redact_sensitive,
                            redact_audit_details)

router = APIRouter(tags=["misc"])


# ---------------- Businesses (multi-tenant, owner-managed) ----------------


@router.get("/api/businesses")
def list_businesses(user=Depends(owner_only), conn=Depends(get_db)):
    if role_of(user) == "superadmin":
        rows = conn.execute(
            "SELECT id, name, is_active, created_at FROM businesses ORDER BY id"
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, name, is_active, created_at FROM businesses WHERE id=?",
            (biz_id(user),)).fetchall()
    return {"items": [dict(r) for r in rows], "current": biz_id(user)}


@router.post("/api/businesses")
def create_business(payload: dict = Body(...), user=Depends(super_only),
                    conn=Depends(get_db)):
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Business name is required.")
    try:
        cur = conn.execute(
            "INSERT INTO businesses(name, created_at) VALUES(?,?)",
            (name, shop_now()))
    except Exception:
        raise HTTPException(400, "A business with that name already exists.")
    audit.log(conn, user["id"], "create", "business", cur.lastrowid,
              {"name": name})
    return {"ok": True, "id": cur.lastrowid}


@router.put("/api/businesses/{business_id}")
def rename_business(business_id: int, payload: dict = Body(...),
                    user=Depends(owner_only), conn=Depends(get_db)):
    """Owner renames their own business; the shop name follows the rename."""
    row = conn.execute("SELECT id FROM businesses WHERE id=?",
                       (business_id,)).fetchone()
    if not row or business_id != biz_id(user):
        raise HTTPException(404, "Business not found")
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Business name is required.")
    conn.execute("UPDATE businesses SET name=? WHERE id=?",
                 (name, business_id))
    key = ("shop_name" if role_of(user) == "superadmin"
           else _tenant_setting_key(biz_id(user), "shop_name"))
    set_setting(conn, key, name)
    audit.log(conn, user["id"], "update", "business", business_id,
              {"name": name})
    return {"ok": True, "name": name}


# ---------------- Settings ----------------
# The settings table predates tenant ownership. Tenant overrides therefore use
# private namespaced keys; platform settings remain global and super-only.
TENANT_SETTING_KEYS = {
    "shop_name", "currency", "currency_position", "date_format",
    "default_tax_percent", "tax_percent", "receipt_header", "receipt_footer",
    "language", "low_stock_alert", "low_stock_alerts",
}
PLATFORM_SETTING_KEYS = {"archive_retention_days", "ai_enabled"}
TENANT_PREFIX = "tenant:"


def _tenant_setting_key(biz: int, key: str) -> str:
    return f"{TENANT_PREFIX}{biz}:{key}"


@router.get("/api/settings")
def get_settings(user=Depends(current_user), conn=Depends(get_db)):
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    if role_of(user) == "superadmin":
        return {r["key"]: r["value"] for r in rows
                if not r["key"].startswith(TENANT_PREFIX)
                and not is_secret_key(r["key"])}
    biz = biz_id(user)
    prefix = _tenant_setting_key(biz, "")
    values = {r["key"]: r["value"] for r in rows
              if r["key"] in TENANT_SETTING_KEYS}
    values.update({r["key"][len(prefix):]: r["value"] for r in rows
                   if r["key"].startswith(prefix)
                   and r["key"][len(prefix):] in TENANT_SETTING_KEYS})
    return values


@router.put("/api/settings")
def put_settings(payload: dict = Body(...), user=Depends(owner_only),
                 conn=Depends(get_db)):
    is_platform = role_of(user) == "superadmin"
    allowed = TENANT_SETTING_KEYS | PLATFORM_SETTING_KEYS
    if any(k not in allowed or is_secret_key(k) for k in payload):
        raise HTTPException(400, "Unknown or sensitive setting.")
    if not is_platform and any(k in PLATFORM_SETTING_KEYS for k in payload):
        raise HTTPException(403, "Only the platform super admin can change "
                                 "platform settings.")
    biz = biz_id(user)
    for key, value in payload.items():
        storage_key = key if is_platform else _tenant_setting_key(biz, key)
        set_setting(conn, storage_key, value)
    audit.log(conn, user["id"], "update", "settings", None,
              redact_sensitive({k: v for k, v in payload.items()}))
    return {"ok": True}


# ---------------- Global backups (platform only) ----------------
@router.get("/api/backups")
def list_backups(user=Depends(backup_admin), conn=Depends(get_db)):
    rolling_daily_backup(conn)
    items = []
    for row in conn.execute("SELECT * FROM backups ORDER BY id DESC"):
        item = dict(row)
        try:
            item["size"] = safe_backup_path(item["filename"]).stat().st_size
        except (OSError, ValueError):
            item["size"] = 0
        items.append(item)
    # `backups` is the established UI contract; retain `items` for API clients.
    return {"items": items, "backups": items, "folder": str(BACKUP_DIR)}


@router.post("/api/backups")
def new_backup(payload: dict = Body(default={}), user=Depends(backup_admin),
               conn=Depends(get_db)):
    fn = create_backup(conn, kind="manual", note=payload.get("note") or "")
    audit.log(conn, user["id"], "create", "backup", None, {"file": fn})
    return {"ok": True, "filename": fn}


@router.post("/api/backups/{filename}/restore")
def do_restore(filename: str, user=Depends(backup_admin)):
    try:
        safety = restore_backup(filename)
    except FileNotFoundError:
        raise HTTPException(404, "Backup not found")
    except (OSError, ValueError) as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, "restart_required": True,
            "safety_backup": safety,
            "message": "Restored. Restart the application before using it."}


@router.get("/api/backups/{filename}/download")
def download(filename: str, user=Depends(backup_admin)):
    try:
        path = safe_backup_path(filename)
    except ValueError:
        raise HTTPException(400, "Invalid filename")
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Backup not found")
    return FileResponse(str(path), filename=filename)


# ---------------- Audit log (Owner) ----------------
@router.get("/api/audit")
def audit_list(page: int = 1, page_size: int = 50, q: str = "",
               user=Depends(owner_only), conn=Depends(get_db)):
    page = max(page, 1)
    page_size = min(max(page_size, 1), 200)
    where, params = [], []
    if role_of(user) != "superadmin":
        # Audit entries inherit the actor's tenant. Never expose other shops'
        # activity to an owner, including by searching hidden details.
        where.append("u.business_id=?")
        params.append(biz_id(user))
    if q:
        where.append("(a.action LIKE ? OR a.entity LIKE ? OR u.username LIKE ?)")
        params += [f"%{q}%"] * 3
    predicate = f"WHERE {' AND '.join(where)}" if where else ""
    rows = conn.execute(
        f"SELECT a.*, u.username FROM audit_log a LEFT JOIN users u "
        f"ON u.id=a.user_id {predicate} "
        f"ORDER BY a.id DESC LIMIT ? OFFSET ?",
        (*params, page_size, (page - 1) * page_size)).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["details"] = redact_audit_details(item.get("details"))
        items.append(item)
    return {"items": items}


# ---------------- Dashboard ----------------
@router.get("/api/dashboard")
def dashboard(user=Depends(current_user), conn=Depends(get_db)):
    today = shop_now()[:10]
    biz = biz_id(user)
    sales_today = conn.execute(
        "SELECT COALESCE(SUM(total),0) t, COUNT(*) c FROM sales "
        "WHERE status IN ('completed','partial','returned') AND business_id=? AND created_at LIKE ?",
        (biz, today + "%",)).fetchone()
    expenses_today = conn.execute(
        "SELECT COALESCE(SUM(amount),0) t FROM expenses WHERE business_id=? "
        "AND created_at LIKE ?", (biz, today + "%",)).fetchone()
    low_stock = conn.execute(
        "SELECT id, name, stock_qty, min_stock FROM products "
        "WHERE is_archived=0 AND business_id=? AND min_stock > 0 "
        "AND stock_qty <= min_stock ORDER BY stock_qty LIMIT 10",
        (biz,)).fetchall()
    recent = conn.execute(
        "SELECT s.id, s.receipt_no, s.total, s.created_at, c.name AS customer "
        "FROM sales s LEFT JOIN customers c ON c.id=s.customer_id "
        "WHERE s.business_id=? ORDER BY s.id DESC LIMIT 8",
        (biz,)).fetchall()
    month = conn.execute(
        "SELECT COALESCE(SUM(total),0) t FROM sales WHERE status IN ('completed','partial','returned') "
        "AND business_id=? AND created_at LIKE ?",
        (biz, today[:7] + "%",)).fetchone()
    return {"sales_today": sales_today["t"], "count_today": sales_today["c"],
            "expenses_today": expenses_today["t"], "sales_month": month["t"],
            "low_stock": [dict(r) for r in low_stock],
            "recent_sales": [dict(r) for r in recent]}


# ---------------- Global search ----------------
@router.get("/api/search")
def global_search(q: str = "", user=Depends(current_user),
                  conn=Depends(get_db)):
    q = (q or "").strip()
    if not q:
        return {"results": []}
    like = f"%{q}%"
    biz = biz_id(user)
    results = []
    for r in conn.execute(
        "SELECT id, name, barcode, sale_price FROM products WHERE is_archived=0 "
        "AND business_id=? AND (name LIKE ? OR barcode LIKE ? OR sku LIKE ?) "
        "LIMIT 5", (biz, like, like, like)):
        results.append({"kind": "Product", "label": r["name"],
                        "detail": f"{r['barcode'] or ''} · {r['sale_price']}",
                        "go": "#/products"})
    for r in conn.execute(
        "SELECT id, name, phone FROM customers WHERE is_archived=0 AND "
        "business_id=? AND (name LIKE ? OR phone LIKE ?) LIMIT 5",
        (biz, like, like)):
        results.append({"kind": "Customer", "label": r["name"],
                        "detail": r["phone"] or "", "go": "#/customers"})
    for t in conn.execute(
        "SELECT * FROM bb_tables WHERE is_archived=0 AND business_id=?", (biz,)):
        fields = [dict(f) for f in conn.execute(
            "SELECT * FROM bb_fields WHERE table_id=? AND is_archived=0",
            (t["id"],))]
        searchable = [f for f in fields
                      if json.loads(f["settings"] or "{}").get("searchable")]
        if not searchable:
            continue
        conds = " OR ".join(f'"{f["col_name"]}" LIKE ?' for f in searchable)
        try:
            rows = conn.execute(
                f'SELECT id, * FROM "{t["tname"]}" WHERE is_archived=0 AND '
                f"({conds}) LIMIT 3", (like,) * len(searchable)).fetchall()
        except Exception:
            continue
        for row in rows:
            disp = t["name"]
            if t["display_field_id"]:
                df = next((f for f in fields if f["id"] == t["display_field_id"]),
                          None)
                if df:
                    disp = str(row[df["col_name"]] or f"#{row['id']}")
            results.append({"kind": t["name"], "label": disp,
                            "detail": t["description"] or "",
                            "go": f"#/cx/{t['tname']}/{row['id']}"})
    return {"results": results[:20]}


# ---------------- Recycle bin ----------------
@router.get("/api/recycle")
def recycle_bin(user=Depends(current_user), conn=Depends(get_db)):
    items = []
    biz = biz_id(user)
    for table, label in (("products", "Product"), ("customers", "Customer"),
                         ("suppliers", "Supplier")):
        for r in conn.execute(
            f"SELECT id, name, updated_at FROM {table} WHERE is_archived=1 "
            f"AND business_id=?", (biz,)):
            items.append({"kind": label, "table": table, "id": r["id"],
                          "label": r["name"], "when": r["updated_at"]})
    for t in conn.execute(
        "SELECT * FROM bb_tables WHERE is_archived=0 AND business_id=?", (biz,)):
        try:
            df = conn.execute(
                "SELECT col_name FROM bb_fields WHERE id=? AND is_archived=0",
                (t["display_field_id"],)).fetchone()
            label_col = df["col_name"] if df else None
            sel = f', "{label_col}" AS label' if label_col else ""
            for r in conn.execute(
                f'SELECT id{sel}, updated_at FROM "{t["tname"]}" '
                f"WHERE is_archived=1"):
                label = (r["label"] if label_col and "label" in r.keys()
                         else f"#{r['id']}")
                items.append({"kind": t["name"], "table": t["tname"],
                              "id": r["id"], "label": label,
                              "when": r["updated_at"]})
        except Exception:
            pass
    return {"items": items}

