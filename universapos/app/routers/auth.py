"""Auth endpoints: login / logout / me + public shop signup (multi-tenant).

Login identifies a user by (business_id, username): usernames are unique per
shop, not globally. When a username exists in several shops the API answers
409 with the candidate shop list and the UI shows a business picker.
"""
import os

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response

from ..security import (verify_password, hash_password, create_session,
                        destroy_session, user_for_token, role_of, COOKIE_NAME,
                        SESSION_DAYS, login_blocked, record_login_failure,
                        record_login_success, may_sign_in)
from ..routers.deps import current_user
from ..audit import log as audit_log

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/shops")
def public_shops():
    """Active shop names for the login picker and signup page (public info)."""
    from ..db import connect
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT id, name FROM businesses WHERE is_active=1 ORDER BY name"
        ).fetchall()
        return {"shops": [dict(r) for r in rows]}
    finally:
        conn.close()


@router.post("/login")
def login(request: Request, response: Response,
          payload: dict = Body(...)):
    username = (payload.get("username") or "").strip()
    password = payload.get("password") or ""
    business_id = payload.get("business_id")
    ip = request.client.host if request and request.client else "?"
    key = f"{ip}:{username.lower()}"

    wait = login_blocked(key)
    if wait:
        raise HTTPException(429, f"Too many failed sign-ins. Try again in "
                                 f"{max(wait // 60, 1)} minute(s).")

    from ..db import connect
    conn = connect()
    try:
        sql = ("SELECT u.*, b.is_active AS biz_active FROM users u "
               "LEFT JOIN businesses b ON b.id = u.business_id "
               "WHERE u.username=? COLLATE NOCASE AND u.is_active=1")
        params = [username]
        if business_id:
            sql += " AND u.business_id=?"
            params.append(business_id)
        users = conn.execute(sql, params).fetchall()

        if len(users) > 1:
            # Same username in several shops → let the UI ask which shop.
            shops = conn.execute(
                "SELECT DISTINCT b.id, b.name FROM users u "
                "JOIN businesses b ON b.id = u.business_id AND b.is_active=1 "
                "WHERE u.username=? COLLATE NOCASE AND u.is_active=1 "
                "ORDER BY b.name", (username,)).fetchall()
            raise HTTPException(409, {
                "message": "This username exists in several shops — pick yours.",
                "shops": [dict(s) for s in shops]})
        if not users:
            # An AI-only Agent account is not a POS login: say so instead of a
            # bare "wrong password" (agent usernames are public via signup).
            agent = conn.execute(
                "SELECT is_active FROM agents WHERE username=?",
                (username.lower(),)).fetchone()
            if agent:
                raise HTTPException(403, {
                    "message": "This is an AI-only Agent account — it has no "
                               "POS shop, so it cannot sign in here. Sign in "
                               "inside the UniversaPOS AI Agent app on your "
                               "shop computer, under “AI engine”.",
                    "agent_account": True,
                    "agent_active": bool(agent["is_active"]),
                })
            record_login_failure(key)
            raise HTTPException(401, "Wrong username or password.")
        user = users[0]
        if not user["biz_active"]:
            raise HTTPException(403, "This shop has been deactivated. "
                                     "Contact the platform administrator.")
        role = conn.execute("SELECT name FROM roles WHERE id=?",
                            (user["role_id"],)).fetchone()
        if not may_sign_in(role["name"] if role else ""):
            record_login_failure(key)
            raise HTTPException(401, "Wrong username or password.")
        if not verify_password(password, user["password_hash"]):
            record_login_failure(key)
            audit_log(conn, user["id"], "sign_in_failed", "user", user["id"],
                      {"from": ip}, business_id=user["business_id"])
            conn.commit()
            raise HTTPException(401, "Wrong username or password.")
        record_login_success(key)
        token = create_session(user["id"])
        # session cookie for the browser: HttpOnly (no JS access),
        # SameSite=Lax (CSRF protection), Secure whenever we're on HTTPS
        response.set_cookie(
            COOKIE_NAME, token, max_age=SESSION_DAYS * 86400, path="/",
            httponly=True, samesite="lax",
            secure=bool(request) and request.url.scheme == "https")
        return {"token": token,
                "user": {"id": user["id"], "username": user["username"],
                         "display_name": user["display_name"],
                         "business_id": user["business_id"],
                         "role": role["name"] if role else "cashier"}}
    finally:
        conn.close()


@router.post("/signup")
def signup(request: Request, response: Response, payload: dict = Body(...)):
    """Public shop self-registration (cloud mode only).

    Creates the business and its first Owner user, then signs the owner in.
    Local single-shop installations deliberately have no public signup.
    """
    if not os.environ.get("POS_LOCAL") and not os.environ.get("POS_WEB_SIGNUP"):
        raise HTTPException(403, "Shops are created in the Universal POS System desktop app.")
    business_name = (payload.get("business_name") or "").strip()
    username = (payload.get("username") or "").strip()
    display_name = (payload.get("display_name") or "").strip() or username
    password = payload.get("password") or ""
    if not business_name:
        raise HTTPException(400, "Shop name is required.")
    if not username or " " in username:
        raise HTTPException(400, "Username is required (no spaces).")
    if len(password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")

    from ..db import connect, shop_now, set_setting
    conn = connect()
    try:
        # A Shop PC holds one shop (business #1 is the built-in placeholder): once it
        # exists, anyone at the sign-in screen must not be able to add another.
        if os.environ.get("POS_LOCAL") and conn.execute(
                "SELECT 1 FROM businesses WHERE id<>1").fetchone():
            raise HTTPException(403, "This computer already has a shop. Sign in instead.")
        if conn.execute("SELECT 1 FROM businesses WHERE name=? COLLATE NOCASE",
                        (business_name,)).fetchone():
            raise HTTPException(400, "A shop with that name already exists.")
        owner_role = conn.execute(
            "SELECT id FROM roles WHERE name='owner'").fetchone()
        if not owner_role:
            raise HTTPException(500, "Roles not initialised.")
        cur = conn.execute(
            "INSERT INTO businesses(name, is_active, created_at) VALUES(?,1,?)",
            (business_name, shop_now()))
        business_id = cur.lastrowid
        # Receipts and the top bar read this; without it a new shop shows "My Shop".
        set_setting(conn, f"tenant:{business_id}:shop_name", business_name)
        try:
            user_cur = conn.execute(
                "INSERT INTO users(username, password_hash, display_name, "
                "role_id, is_active, business_id, created_at) "
                "VALUES(?,?,?,?,1,?,?)",
                (username, hash_password(password), display_name,
                 owner_role["id"], business_id, shop_now()))
        except Exception:
            raise HTTPException(400, "That username is not available — "
                                     "pick another.")
        conn.commit()
        audit_log(conn, user_cur.lastrowid, "create", "business", business_id,
                  {"name": business_name, "source": "signup"})
        audit_log(conn, user_cur.lastrowid, "create", "user",
                  user_cur.lastrowid,
                  {"username": username, "role": "owner", "source": "signup"})
        conn.commit()
        token = create_session(user_cur.lastrowid)
        response.set_cookie(
            COOKIE_NAME, token, max_age=SESSION_DAYS * 86400, path="/",
            httponly=True, samesite="lax",
            secure=bool(request) and request.url.scheme == "https")
        return {"ok": True, "token": token,
                "user": {"id": user_cur.lastrowid, "username": username,
                         "display_name": display_name,
                         "business_id": business_id, "role": "owner"}}
    finally:
        conn.close()


@router.post("/logout")
def logout(request: Request, response: Response):
    """Revoke the presented server-side token even if the user is now inactive
    or the session expired. Always clear the browser cookie as well."""
    tokens = set()
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer ") and auth[7:].strip():
        tokens.add(auth[7:].strip())
    cookie_token = request.cookies.get(COOKIE_NAME, "")
    if cookie_token:
        tokens.add(cookie_token)
    for token in tokens:
        destroy_session(token)
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(user=Depends(current_user)):
    return {"id": user["id"], "username": user["username"],
            "display_name": user["display_name"],
            "business_id": user["business_id"],
            "role": role_of(user)}
