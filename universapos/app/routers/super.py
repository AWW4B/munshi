"""Platform super admin: tenant overview, onboarding, activation (cloud mode).

The seeded `admin` account (role `superadmin`) manages every shop:
  GET  /api/super/overview                all tenants + usage + AI costs
  POST /api/super/businesses              create a tenant + its Owner user
  PUT  /api/super/businesses/{id}/active  activate / deactivate a tenant
"""
from fastapi import APIRouter, Body, Depends, HTTPException
import json

from .. import audit
from ..audit import log as audit_log
from ..db import connect, shop_now
from .deps import current_user, super_only

router = APIRouter(prefix="/api/super", tags=["super"],
                   dependencies=[Depends(super_only)])


def _ai_tenant_usage():
    """Per-tenant AI usage from the pos-ai JSONL audit trail (if installed)."""
    try:
        from pos_ai import observability
        return observability.tenant_usage()
    except Exception:  # noqa: BLE001 — AI engine optional
        return {}


@router.get("/overview")
def overview(user=Depends(current_user)):
    """Every tenant with its size, activity and AI usage (cross-tenant)."""
    conn = connect()
    try:
        usage = _ai_tenant_usage()
        items = []
        for b in conn.execute(
                "SELECT id, name, is_active, created_at FROM businesses "
                "ORDER BY id").fetchall():
            bid = b["id"]
            u = usage.get(bid) or {}
            try:
                users = conn.execute(
                    "SELECT COUNT(*) c FROM users WHERE business_id=?",
                    (bid,)).fetchone()["c"]
                products = conn.execute(
                    "SELECT COUNT(*) c FROM products WHERE business_id=?",
                    (bid,)).fetchone()["c"]
                sales = conn.execute(
                    "SELECT COUNT(*) c, COALESCE(SUM(total),0) t FROM sales "
                    "WHERE business_id=?", (bid,)).fetchone()
            except Exception:  # noqa: BLE001 — table may not exist yet
                users = products = 0
                sales = {"c": 0, "t": 0}
            items.append({
                "id": bid, "name": b["name"], "is_active": b["is_active"],
                "created_at": b["created_at"],
                "users": users, "products": products,
                "sales": sales["c"], "sales_total": sales["t"],
                "ai_requests": u.get("requests", 0),
                "ai_cost_usd": u.get("cost_usd", 0.0),
                "ai_tokens": u.get("tokens_in", 0) + u.get("tokens_out", 0),
            })
        return {"businesses": items,
                "totals": {"businesses": len(items),
                           "active": sum(1 for i in items if i["is_active"]),
                           "users": sum(i["users"] for i in items),
                           "sales": sum(i["sales"] for i in items),
                           "sales_total": sum(i["sales_total"] for i in items),
                           "ai_cost_usd": round(sum(i["ai_cost_usd"] for i in items), 6)}}
    finally:
        conn.close()


@router.post("/businesses")
def create_business(payload: dict = Body(...), user=Depends(current_user)):
    """Onboard a tenant: shop + its first Owner user, in one transaction."""
    name = (payload.get("name") or "").strip()
    owner_username = (payload.get("owner_username") or "").strip()
    owner_password = payload.get("owner_password") or ""
    display_name = ((payload.get("owner_display_name") or "").strip()
                    or owner_username)
    if not name:
        raise HTTPException(400, "Shop name is required.")
    if not owner_username or " " in owner_username:
        raise HTTPException(400, "Owner username is required (no spaces).")
    if len(owner_password) < 8:
        raise HTTPException(400, "Owner password must be at least 8 characters.")
    conn = connect()
    try:
        if conn.execute("SELECT 1 FROM businesses WHERE name=? COLLATE NOCASE",
                        (name,)).fetchone():
            raise HTTPException(400, "A shop with that name already exists.")
        from ..security import hash_password
        owner_role = conn.execute(
            "SELECT id FROM roles WHERE name='owner'").fetchone()
        cur = conn.execute(
            "INSERT INTO businesses(name, is_active, created_at) VALUES(?,1,?)",
            (name, shop_now()))
        bid = cur.lastrowid
        try:
            ucur = conn.execute(
                "INSERT INTO users(username, password_hash, display_name, "
                "role_id, is_active, business_id, created_at) "
                "VALUES(?,?,?,?,1,?,?)",
                (owner_username, hash_password(owner_password), display_name,
                 owner_role["id"], bid, shop_now()))
        except Exception:
            raise HTTPException(400, "That username is already used in "
                                     "another shop — pick another.")
        conn.commit()
        audit_log(conn, user["id"], "create", "business", bid, {"name": name})
        audit_log(conn, user["id"], "create", "user", ucur.lastrowid,
                  {"username": owner_username, "role": "owner",
                   "business_id": bid})
        conn.commit()
        return {"ok": True, "id": bid}
    finally:
        conn.close()


@router.put("/businesses/{business_id}/active")
def set_active(business_id: int, payload: dict = Body(...),
               user=Depends(current_user)):
    """Deactivating a tenant blocks its logins and kills its live sessions."""
    active = 1 if payload.get("active") else 0
    conn = connect()
    try:
        row = conn.execute("SELECT id, name FROM businesses WHERE id=?",
                           (business_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Business not found.")
        if business_id == 1 and not active:
            raise HTTPException(400, "The platform business cannot be "
                                     "deactivated.")
        conn.execute("UPDATE businesses SET is_active=? WHERE id=?",
                     (active, business_id))
        if not active:
            conn.execute(
                "DELETE FROM sessions WHERE user_id IN "
                "(SELECT id FROM users WHERE business_id=?)", (business_id,))
        conn.commit()
        audit_log(conn, user["id"], "update", "business", business_id,
                  {"name": row["name"], "is_active": bool(active)})
        conn.commit()
        return {"ok": True, "is_active": bool(active)}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Tenant drill-down: full detail on one shop + the platform AI query log
# ---------------------------------------------------------------------------
_CORE_TABLES = ("products", "sales", "sale_items", "payments", "customers",
                "suppliers", "expenses", "purchases", "purchase_items",
                "stock_movements", "audit")


@router.get("/businesses/{business_id}")
def business_detail(business_id: int, user=Depends(current_user)):
    """Everything about one tenant: owner, users, schema, sizes, AI usage."""
    conn = connect()
    try:
        b = conn.execute(
            "SELECT id, name, is_active, created_at FROM businesses WHERE id=?",
            (business_id,)).fetchone()
        if not b:
            raise HTTPException(404, "Business not found.")
        owner = conn.execute(
            "SELECT u.username, u.display_name FROM users u "
            "JOIN roles r ON r.id=u.role_id "
            "WHERE u.business_id=? AND r.name='owner' "
            "ORDER BY u.id LIMIT 1", (business_id,)).fetchone()
        users = [dict(u) for u in conn.execute(
            "SELECT u.id, u.username, u.display_name, "
            "COALESCE(r.name,'?') AS role, u.is_active, u.created_at "
            "FROM users u LEFT JOIN roles r ON r.id=u.role_id "
            "WHERE u.business_id=? ORDER BY u.id", (business_id,)).fetchall()]

        # Schema: core tables + every Builder-generated list (cx_*), with
        # columns and per-tenant row counts.
        tables = []
        names = [r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND (name IN (?,?,?,?,?,?,?,?,?,?,?) OR name LIKE 'cx\\_%' ESCAPE '\\')",
            _CORE_TABLES).fetchall()]
        for t in sorted(names):
            try:
                cols = [dict(c) for c in conn.execute(
                    f"PRAGMA table_info(\"{t}\")").fetchall()]
                colnames = {c["name"] for c in cols}
                if "business_id" in colnames:
                    rows = conn.execute(
                        f'SELECT COUNT(*) c FROM "{t}" WHERE business_id=?',
                        (business_id,)).fetchone()["c"]
                elif t.startswith("cx_") and "id" in colnames:
                    # Builder lists keep tenant scope via bb_tables ownership
                    rows = conn.execute(
                        f'SELECT COUNT(*) c FROM "{t}"').fetchone()["c"]
                else:
                    rows = None
                if rows:
                    tables.append({"name": t, "rows": rows,
                                   "columns": [c["name"] for c in cols]})
            except Exception:  # noqa: BLE001 — table may not exist yet
                continue
        # Builder list definitions (names behind the cx_* tables)
        try:
            lists = [dict(l) for l in conn.execute(
                "SELECT id, name, tname, is_archived FROM bb_tables "
                "WHERE business_id=? ORDER BY id", (business_id,)).fetchall()]
        except Exception:  # noqa: BLE001 — builder not initialized
            lists = []
        u = _ai_tenant_usage().get(business_id) or {}
        return {"business": dict(b),
                "owner": dict(owner) if owner else None,
                "users": users, "schema": tables, "builder_lists": lists,
                "ai": {"requests": u.get("requests", 0),
                       "cost_usd": u.get("cost_usd", 0.0),
                       "tokens": u.get("tokens_in", 0) + u.get("tokens_out", 0)}}
    finally:
        conn.close()


# Shop conversation text and data shapes stay with the shop.
PRIVATE = {"question", "sql", "answer", "tables"}


@router.get("/ai-log")
def ai_log(business_id: int | None = None, limit: int = 100,
           user=Depends(current_user)):
    """AI usage metadata: who, when, cost and errors. Never question or answer text.
    Reads the pos-ai JSONL audit trail (data/ai_analytics.jsonl)."""
    limit = min(max(limit, 1), 500)
    path = None
    try:
        from pos_ai import config as pos_ai_config
        path = getattr(pos_ai_config, "ANALYTICS_PATH", None)
    except Exception:  # noqa: BLE001 — AI engine optional
        pass
    if path is None:
        from ..db import DATA_DIR
        path = DATA_DIR / "ai_analytics.jsonl"
    items = []
    if path.is_file():
        try:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    if rec.get("type") != "request":
                        continue
                    # Agent (pos-agent) usage lives in the same trail but is
                    # presented on the AI Agents page, not in the tenant log.
                    if rec.get("source") == "agent":
                        continue
                    if (business_id is not None
                            and rec.get("business_id") != business_id):
                        continue
                    items.append({k: v for k, v in rec.items() if k not in PRIVATE})
        except OSError:
            pass
    return {"items": items[-limit:][::-1], "total": len(items)}