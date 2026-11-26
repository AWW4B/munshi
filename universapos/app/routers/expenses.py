"""Expenses and Users (owner-managed)."""
from fastapi import APIRouter, Body, Depends, HTTPException

from ..db import get_db, utcnow
from .. import audit
from ..security import hash_password, role_of
from ..routers.deps import current_user, owner_only, biz_id

router = APIRouter(tags=["expenses"])


@router.get("/api/expenses")
def list_expenses(page: int = 1, page_size: int = 25,
                  user=Depends(current_user), conn=Depends(get_db)):
    rows = conn.execute(
        "SELECT e.*, u.display_name AS user_name FROM expenses e "
        "LEFT JOIN users u ON u.id=e.user_id WHERE e.business_id=? "
        "ORDER BY e.id DESC LIMIT ? OFFSET ?",
        (biz_id(user), page_size, (page - 1) * page_size)).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/api/expenses")
def create_expense(payload: dict = Body(...), user=Depends(current_user),
                   conn=Depends(get_db)):
    amount = payload.get("amount")
    if amount is None or float(amount) <= 0:
        raise HTTPException(400, "Amount must be a positive number.")
    cur = conn.execute(
        "INSERT INTO expenses(category, amount, paid_to, note, user_id, "
        "business_id, created_at) VALUES(?,?,?,?,?,?,?)",
        ((payload.get("category") or "General"),
         float(amount), payload.get("paid_to") or "",
         payload.get("note") or "", user["id"], biz_id(user), utcnow()))
    audit.log(conn, user["id"], "create", "expense", cur.lastrowid,
              {"amount": amount})
    return {"ok": True, "id": cur.lastrowid}


# ---------------- Users (Owner only) ----------------------------------------
users_router = APIRouter(prefix="/api/users", tags=["users"],
                         dependencies=[Depends(owner_only)])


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
    return {"items": items, "users": items,
            "roles": [dict(r) for r in roles]}


@users_router.post("")
def create_user(payload: dict = Body(...), user=Depends(current_user),
                conn=Depends(get_db)):
    username = (payload.get("username") or "").strip()
    password = payload.get("password") or ""
    if not username:
        raise HTTPException(400, "Username is required.")
    if len(password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    role_name = payload.get("role") or "cashier"
    if role_name == "superadmin" and role_of(user) != "superadmin":
        raise HTTPException(403, "Only the platform super admin can assign "
                                 "the superadmin role.")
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
             biz_id(user), utcnow()))
    except Exception:
        raise HTTPException(400, "That username is already taken.")
    audit.log(conn, user["id"], "create", "user", cur.lastrowid,
              {"username": username, "role": role_name,
               "business_id": biz_id(user)})
    return {"ok": True, "id": cur.lastrowid}


@users_router.put("/{user_id}")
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
    if target["role_name"] == "superadmin" and role_of(user) != "superadmin":
        raise HTTPException(403, "Tenant owners cannot modify a platform "
                                 "super admin.")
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
        if role_name == "superadmin" and role_of(user) != "superadmin":
            raise HTTPException(403, "Only the platform super admin can assign "
                                     "the superadmin role.")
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
