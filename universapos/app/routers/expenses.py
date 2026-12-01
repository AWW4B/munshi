"""Expenses and Users (owner-managed)."""
from fastapi import APIRouter, Body, Depends, HTTPException

from ..db import atomic, get_db, shop_now
from .. import audit
from ..security import RANK, hash_password, rank_of, role_of, too_long
from ..routers.deps import current_user, owner_only, biz_id
from ..services.operations import begin_idempotent, finish_idempotent, request_key, savepoint
from ..services import cash

router = APIRouter(tags=["expenses"])


@router.get("/api/expenses")
def list_expenses(page: int = 1, page_size: int = 25, category: str = "",
                  date_from: str = "", date_to: str = "",
                  user=Depends(current_user), conn=Depends(get_db)):
    page, page_size = max(page, 1), min(max(page_size, 1), 200)
    where, params = ["e.business_id=?"], [biz_id(user)]
    if role_of(user) == "cashier":  # a cashier sees what they entered, not the shop's expenses
        where.append("e.user_id=?")
        params.append(user["id"])
    if category.strip():
        where.append("e.category LIKE ?")
        params.append(f"%{category.strip()}%")
    if date_from:
        where.append("e.created_at >= ?")
        params.append(date_from)
    if date_to:
        where.append("e.created_at <= ?")
        params.append(date_to + " 23:59:59")
    wsql = " AND ".join(where)
    total = conn.execute(f"SELECT COUNT(*) AS c, COALESCE(SUM(e.amount),0) AS s FROM expenses e WHERE {wsql}",
                         params).fetchone()
    rows = conn.execute(
        "SELECT e.*, u.display_name AS user_name, "
        "EXISTS(SELECT 1 FROM expenses r WHERE r.reverses_id=e.id) AS reversed "
        f"FROM expenses e LEFT JOIN users u ON u.id=e.user_id WHERE {wsql} "
        "ORDER BY e.created_at DESC, e.id DESC LIMIT ? OFFSET ?",
        (*params, page_size, (page - 1) * page_size)).fetchall()
    return {"items": [dict(r) for r in rows], "total": total["c"], "sum": total["s"]}


def _amount(value) -> float:
    try:
        amount = float(value)
    except (TypeError, ValueError):
        amount = 0
    if not 0 < amount < 1e12:
        raise HTTPException(400, "Amount must be a positive number.")
    return amount


def _insert(conn, user, category, amount, paid_to, note, created_at, reverses=None, method="cash") -> int:
    return conn.execute(
        "INSERT INTO expenses(category, amount, paid_to, note, user_id, "
        "business_id, created_at, reverses_id, method) VALUES(?,?,?,?,?,?,?,?,?)",
        (category, amount, paid_to, note, user["id"], biz_id(user), created_at, reverses, method)).lastrowid


@router.post("/api/expenses")
def create_expense(payload: dict = Body(...), user=Depends(current_user),
                   conn=Depends(get_db)):
    amount = _amount(payload.get("amount"))
    biz, key = biz_id(user), request_key(payload)
    with savepoint(conn):
        replay = begin_idempotent(conn, biz, user["id"], "expense", key, payload)
        if replay is not None:
            return replay
        new = _insert(conn, user, payload.get("category") or "General", amount,
                      payload.get("paid_to") or "", payload.get("note") or "", shop_now(),
                      method=cash.method(conn, biz, payload.get("method")))
        audit.log(conn, user["id"], "create", "expense", new, {"amount": amount})
        response = {"ok": True, "id": new}
        finish_idempotent(conn, biz, user["id"], "expense", key, response)
    return response


@router.post("/api/expenses/{expense_id}/reverse")
def reverse_expense(expense_id: int, payload: dict = Body(default={}),
                    user=Depends(current_user), conn=Depends(get_db)):
    """Cancel a wrong entry with an opposite one, optionally adding the corrected entry.
    Nothing is overwritten. Both are dated as the original, so that day's totals are right."""
    if role_of(user) not in ("owner", "manager", "superadmin"):
        raise HTTPException(403, "Manager or owner permission is required.")
    corrected = payload.get("replacement")
    amount = _amount(corrected.get("amount")) if corrected else None
    with savepoint(conn):
        conn.execute("UPDATE expenses SET amount=amount WHERE id=? AND business_id=?",
                     (expense_id, biz_id(user)))  # write lock: one reversal only
        old = conn.execute("SELECT * FROM expenses WHERE id=? AND business_id=?",
                           (expense_id, biz_id(user))).fetchone()
        if not old:
            raise HTTPException(404, "Expense not found")
        if old["reverses_id"] or conn.execute("SELECT 1 FROM expenses WHERE reverses_id=?",
                                               (expense_id,)).fetchone():
            raise HTTPException(409, "This entry has already been reversed.")
        _insert(conn, user, old["category"], -old["amount"], old["paid_to"],
                f"Reversal of {old['category']} {old['amount']:g}", old["created_at"], expense_id, old["method"] or "cash")
        new = None
        if corrected:
            new = _insert(conn, user, corrected.get("category") or old["category"], amount,
                          corrected.get("paid_to", old["paid_to"]) or "", corrected.get("note") or "",
                          old["created_at"], method=cash.method(conn, biz_id(user), corrected.get("method") or old["method"]))
        audit.log(conn, user["id"], "reverse", "expense", expense_id,
                  {"amount": old["amount"], "corrected_to": amount, "new_id": new},
                  business_id=biz_id(user))
    return {"ok": True, "id": new}


# ---------------- Users (Owner only) ----------------------------------------
users_router = APIRouter(prefix="/api/users", tags=["users"],
                         dependencies=[Depends(owner_only)])


def _below(user, role_name):
    if RANK.get(role_name, 0) >= RANK.get(rank_of(user), 0):
        raise HTTPException(403, "You can only manage roles below your own.")


@users_router.get("")
def list_users(user=Depends(current_user), conn=Depends(get_db)):
    rows = conn.execute(
        "SELECT u.id, u.username, u.display_name, u.is_active, u.created_at, "
        "r.name AS role FROM users u LEFT JOIN roles r ON r.id=u.role_id "
        "WHERE u.business_id=? ORDER BY u.id",
        (biz_id(user),)).fetchall()
    if role_of(user) == "superadmin":
        roles = conn.execute("SELECT id, name FROM roles ORDER BY id").fetchall()
    else:
        roles = conn.execute(
            "SELECT id, name FROM roles WHERE name<>'superadmin' ORDER BY id"
        ).fetchall()
    items = [dict(r) for r in rows]
    mine = RANK.get(rank_of(user), 0)
    return {"items": items, "users": items,
            "roles": [dict(r) for r in roles if RANK.get(r["name"], 0) < mine]}


@users_router.post("")
@atomic
def create_user(payload: dict = Body(...), user=Depends(current_user),
                conn=Depends(get_db)):
    username = (payload.get("username") or "").strip()
    password = payload.get("password") or ""
    if why := too_long(username, password, payload.get("display_name")):
        raise HTTPException(400, why)
    if not username:
        raise HTTPException(400, "Username is required.")
    if len(password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    role_name = payload.get("role") or "cashier"
    _below(user, role_name)
    role = conn.execute("SELECT id FROM roles WHERE name=?",
                        (role_name,)).fetchone()
    if not role:
        raise HTTPException(400, "Unknown role.")
    try:
        cur = conn.execute(
            "INSERT INTO users(username, password_hash, display_name, role_id, "
            "is_active, business_id, created_at) VALUES(?,?,?,?,1,?,?)",
            (username, hash_password(password),
             payload.get("display_name") or username, role["id"],
             biz_id(user), shop_now()))
    except Exception:
        raise HTTPException(400, "That username is already taken.")
    audit.log(conn, user["id"], "create", "user", cur.lastrowid,
              {"username": username, "role": role_name,
               "business_id": biz_id(user)})
    return {"ok": True, "id": cur.lastrowid}


@users_router.put("/{user_id}")
@atomic
def update_user(user_id: int, payload: dict = Body(...),
                user=Depends(current_user), conn=Depends(get_db)):
    biz = biz_id(user)
    target = conn.execute(
        "SELECT u.*, r.name AS role_name FROM users u "
        "LEFT JOIN roles r ON r.id=u.role_id "
        "WHERE u.id=? AND u.business_id=?", (user_id, biz)).fetchone()
    if not target:
        # Do not disclose whether the id exists in another tenant.
        raise HTTPException(404, "User not found")
    if target["id"] != user["id"]:
        _below(user, target["role_name"])
    # Nobody can lock themselves, and so the shop, out.
    if target["id"] == user["id"] and (
            payload.get("role") not in (None, "", target["role_name"])
            or ("is_active" in payload and not payload["is_active"])):
        raise HTTPException(400, "You cannot change your own role or switch yourself off.")
    if why := too_long("", str(payload.get("password") or ""), payload.get("display_name")):
        raise HTTPException(400, why)
    if payload.get("password"):
        if len(payload["password"]) < 8:
            raise HTTPException(400, "Password must be at least 8 characters.")
        conn.execute(
            "UPDATE users SET password_hash=? WHERE id=? AND business_id=?",
            (hash_password(payload["password"]), user_id, biz))
        # A new password invalidates every existing session of that user.
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    if payload.get("display_name"):
        conn.execute(
            "UPDATE users SET display_name=? WHERE id=? AND business_id=?",
            (payload["display_name"], user_id, biz))
    if payload.get("role"):
        role_name = payload["role"]
        if role_name != target["role_name"]:
            _below(user, role_name)
        role = conn.execute("SELECT id FROM roles WHERE name=?",
                            (role_name,)).fetchone()
        if not role:
            raise HTTPException(400, "Unknown role.")
        if target["username"] == "admin" and role_name != "superadmin":
            raise HTTPException(400, "The platform admin must remain a super "
                                     "admin.")
        conn.execute(
            "UPDATE users SET role_id=? WHERE id=? AND business_id=?",
            (role["id"], user_id, biz))
    if "is_active" in payload and target["id"] != user["id"]:
        conn.execute(
            "UPDATE users SET is_active=? WHERE id=? AND business_id=?",
            (1 if payload["is_active"] else 0, user_id, biz))
    changed = sorted(k for k in payload if k in
                     {"password", "display_name", "role", "is_active"})
    audit.log(conn, user["id"], "update", "user", user_id,
              {"username": target["username"], "business_id": biz,
               "changed_fields": changed})
    return {"ok": True}
