"""Auth endpoints: login / logout / me + public shop signup (multi-tenant).

Login identifies a user by (business_id, username): usernames are unique per
shop, not globally. When a username exists in several shops the API answers
409 with the candidate shop list and the UI shows a business picker.
"""
import os
import secrets

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response

from ..security import (PBKDF2_ITERATIONS, verify_password, hash_password, create_session,
                        destroy_session, user_for_token, role_of, rank_of, COOKIE_NAME,
                        SESSION_DAYS, login_blocked, record_login_failure,
                        record_login_success, may_sign_in, too_long, MAX_USERNAME)
from ..routers.deps import current_user
from ..audit import log as audit_log

from ..db import connect, get_setting, set_setting, tx
from .. import accounts, cloud, web_dashboard

router = APIRouter(prefix="/api/auth", tags=["auth"])


# no letters or digits that look alike on paper
_CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _plain_code(text) -> str:
    return "".join(c for c in str(text or "")[:64].upper() if c.isalnum())


def _new_code() -> tuple[str, str]:
    """(what the owner writes down, what is stored)."""
    code = "".join(secrets.choice(_CODE_LETTERS) for _ in range(16))
    return "-".join(code[i:i + 4] for i in range(0, 16, 4)), hash_password(code)


def _code_setting(business_id: int) -> str:
    # "token" in the name keeps it out of settings responses and audit details
    return f"tenant:{business_id}:owner_recovery_token"


def _new_password(password) -> str:
    password = str(password or "")
    if why := too_long("", password):
        raise HTTPException(400, why)
    if len(password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    return password


def _signed_in(response: Response, request: Request, user_id: int) -> str:
    token = create_session(user_id)
    response.set_cookie(COOKIE_NAME, token, max_age=SESSION_DAYS * 86400, path="/", httponly=True,
                        samesite="lax", secure=request.url.scheme == "https")
    return token


@router.post("/password")
def change_password(request: Request, response: Response, payload: dict = Body(...), user=Depends(current_user)):
    """Anyone changes their own password; every other sign-in of theirs ends."""
    key = f"password:{user['id']}"
    if wait := login_blocked(key):
        raise HTTPException(429, f"Too many failed attempts — try again in {wait // 60 + 1} minutes.")
    password = _new_password(payload.get("new_password"))
    if not verify_password(str(payload.get("current_password") or ""), user["password_hash"]):
        record_login_failure(key)
        raise HTTPException(400, "The current password is not right.")
    record_login_success(key)
    hashed = hash_password(password)
    conn = connect()
    try:
        with tx(conn):
            conn.execute("UPDATE users SET password_hash=?, must_change_password=0 WHERE id=?", (hashed, user["id"]))
            conn.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
            audit_log(conn, user["id"], "password_changed", "user", user["id"], {}, business_id=user["business_id"])
            web_dashboard.rekey(conn, user["business_id"], user["username"], password)
    finally:
        conn.close()
    accounts.push(user["id"])  # the online copy of the sign-in follows
    return {"ok": True, "token": _signed_in(response, request, user["id"])}


@router.post("/recovery-code")
def recovery_code(payload: dict = Body(...), user=Depends(current_user)):
    """A new code for the Business Owner; the old one stops working."""
    if rank_of(user) != "business_owner":
        raise HTTPException(403, "Only the Business Owner has a recovery code.")
    key = f"password:{user['id']}"
    if wait := login_blocked(key):
        raise HTTPException(429, f"Too many failed attempts — try again in {wait // 60 + 1} minutes.")
    if not verify_password(str(payload.get("current_password") or ""), user["password_hash"]):
        record_login_failure(key)
        raise HTTPException(400, "The current password is not right.")
    record_login_success(key)
    code, stored = _new_code()
    conn = connect()
    try:
        with tx(conn):
            set_setting(conn, _code_setting(user["business_id"]), stored)
            audit_log(conn, user["id"], "recovery_code_new", "user", user["id"], {}, business_id=user["business_id"])
    finally:
        conn.close()
    return {"recovery_code": code}


@router.post("/recover")
def recover(request: Request, payload: dict = Body(...)):
    """A forgotten Business Owner password, set again with the recovery code. The code works once."""
    username = str(payload.get("username") or "").strip()
    if too_long(username, ""):
        raise HTTPException(400, "Wrong username or recovery code.")
    ip = request.client.host if request.client else "?"
    # the computer's own limit as well, so trying many names does not get more guesses
    keys = (f"recover:{username.casefold()}:{ip}", f"recover:{ip}")
    if wait := max(map(login_blocked, keys)):
        raise HTTPException(429, f"Too many failed attempts — try again in {wait // 60 + 1} minutes.")
    password = _new_password(payload.get("new_password"))
    code = _plain_code(payload.get("recovery_code"))
    conn = connect()
    try:
        owners = conn.execute(
            "SELECT u.id, u.business_id FROM users u JOIN roles r ON r.id=u.role_id "
            "WHERE u.username=? COLLATE NOCASE AND r.name='business_owner' AND u.is_active=1", (username,)).fetchall()
        found = next((o for o in owners if verify_password(
            code, get_setting(conn, _code_setting(o["business_id"]), "") or _NOBODY)), None)
        if not owners:
            verify_password(code, _NOBODY)
        if not found:
            for k in keys:
                record_login_failure(k)
            raise HTTPException(400, "Wrong username or recovery code.")
        hashed, (fresh, stored) = hash_password(password), _new_code()
        with tx(conn):
            conn.execute("UPDATE users SET password_hash=?, must_change_password=0 WHERE id=?", (hashed, found["id"]))
            conn.execute("DELETE FROM sessions WHERE user_id=?", (found["id"],))
            set_setting(conn, _code_setting(found["business_id"]), stored)
            web_dashboard.rekey(conn, found["business_id"], username, password)
            audit_log(conn, found["id"], "password_recovered", "user", found["id"], {"from": ip},
                      business_id=found["business_id"])
    finally:
        conn.close()
    for k in keys:
        record_login_success(k)
    return {"ok": True, "recovery_code": fresh}


def _shown(rank: str) -> str:
    return "owner" if rank == "business_owner" else rank
# Checked when the name is unknown, so that takes as long as a wrong password. A fixed value that matches nothing:
# making a real hash here would slow every start of the app.
_NOBODY = f"pbkdf2${PBKDF2_ITERATIONS}${'0' * 32}${'0' * 64}"


@router.get("/shops")
def public_shops():
    """Only whether a shop exists here: the sign-in screen needs that to offer creating one. No names."""
    from ..db import connect
    conn = connect()
    try:
        return {"has_shop": bool(conn.execute("SELECT 1 FROM businesses WHERE id<>1 LIMIT 1").fetchone())}
    finally:
        conn.close()


def _adopt(conn, found: dict) -> None:
    """Set an owner account up on this computer: the shop (empty) and its Business Owner, with the password hash the online service kept."""
    from ..db import shop_now, set_setting, tx
    with tx(conn):
        role = conn.execute("SELECT id FROM roles WHERE name='business_owner'").fetchone()
        business = conn.execute("INSERT INTO businesses(name, is_active, created_at) VALUES(?,1,?)",
                                (found["business_name"] or "My shop", shop_now())).lastrowid
        set_setting(conn, f"tenant:{business}:shop_name", found["business_name"] or "My shop")
        user = conn.execute(
            "INSERT INTO users(username, password_hash, display_name, role_id, is_active, business_id, created_at) VALUES(?,?,?,?,1,?,?)",
            (found["username"], found["hash"], found["display_name"] or found["username"], role["id"], business, shop_now())).lastrowid
        set_setting(conn, f"tenant:{business}:cloud_owner_hash", found["hash"])
        audit_log(conn, user, "create", "business", business, {"name": found["business_name"], "source": "online account"})
    try:  # known online at once, so an account set up for the assistant in advance (a judge's) has it ready without anyone being asked
        cloud.ensure_registered(conn, business)
    except Exception:  # offline or refused: it registers later, when the assistant is first used
        pass


@router.post("/login")
def login(request: Request, response: Response,
          payload: dict = Body(...)):
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "")
    business_id = payload.get("business_id")
    if len(username) > MAX_USERNAME or len(password) > 1024:
        raise HTTPException(400, "That username or password is too long.")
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

        # A new computer with no shop yet: an owner account made elsewhere can sign in here once the online service knows it.
        if not users and os.environ.get("POS_LOCAL") and not conn.execute("SELECT 1 FROM businesses WHERE id<>1").fetchone():
            try:
                found = accounts.pull(username, password)
            except cloud.Offline:
                raise HTTPException(503, "This computer has no shop yet. Signing in with an existing account needs internet "
                                         "this first time. No internet? Create a new shop here instead.")
            if found:
                _adopt(conn, found)
                users = conn.execute(sql, params).fetchall()

        # Nothing is said about who exists until the password is right. The same work is done for an unknown
        # name, so the time taken says nothing either.
        if not users:
            verify_password(password, _NOBODY)
        right = [u for u in users if verify_password(password, u["password_hash"])]
        roles = {u["id"]: conn.execute("SELECT name FROM roles WHERE id=?", (u["role_id"],)).fetchone() for u in right}
        right = [u for u in right if may_sign_in(roles[u["id"]]["name"] if roles[u["id"]] else "")]
        if not right:
            record_login_failure(key)
            for u in users:
                audit_log(conn, u["id"], "sign_in_failed", "user", u["id"], {"from": ip}, business_id=u["business_id"])
            conn.commit()
            raise HTTPException(401, "Wrong username or password.")
        open_shops = [u for u in right if u["biz_active"]]
        if not open_shops:
            raise HTTPException(403, "This shop has been deactivated. Contact the platform administrator.")
        if len(open_shops) > 1:
            # the same name and password in several shops: now it is safe to ask which one
            ids = [u["business_id"] for u in open_shops]
            shops = conn.execute(f"SELECT id, name FROM businesses WHERE id IN ({','.join('?' * len(ids))}) ORDER BY name",
                                 ids).fetchall()
            raise HTTPException(409, {"message": "This username exists in several shops — pick yours.",
                                      "shops": [dict(x) for x in shops]})
        user = open_shops[0]
        role = roles[user["id"]]
        record_login_success(key)
        if role and role["name"] == "business_owner":
            accounts.push(user["id"])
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
                         "role": _shown(role["name"] if role else "cashier"),
                         "rank": role["name"] if role else "cashier"}}
    finally:
        conn.close()


@router.post("/signup")
def signup(request: Request, response: Response, payload: dict = Body(...)):
    """Public shop self-registration (cloud mode only).

    Creates the business and its first Owner user, then signs the owner in.
    Local single-shop installations deliberately have no public signup.
    """
    if not os.environ.get("POS_LOCAL") and not os.environ.get("POS_WEB_SIGNUP"):
        raise HTTPException(403, "Shops are created in the Tez Khata desktop app.")
    business_name = (payload.get("business_name") or "").strip()
    username = (payload.get("username") or "").strip()
    display_name = (payload.get("display_name") or "").strip() or username
    password = payload.get("password") or ""
    if why := too_long(username, password, business_name, display_name):
        raise HTTPException(400, why)
    if not business_name:
        raise HTTPException(400, "Shop name is required.")
    if not username or " " in username:
        raise HTTPException(400, "Username is required (no spaces).")
    if len(password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")

    from ..db import connect, shop_now, set_setting, tx
    hashed = hash_password(password)  # slow on purpose, so done before the write lock is taken
    conn = connect()
    try:
        recovery, stored = _new_code()
        with tx(conn):  # the checks, the shop and its first account together
            # A Shop PC holds one shop (business #1 is the built-in placeholder): once it
            # exists, anyone at the sign-in screen must not be able to add another.
            if os.environ.get("POS_LOCAL") and conn.execute(
                    "SELECT 1 FROM businesses WHERE id<>1").fetchone():
                raise HTTPException(403, "This computer already has a shop. Sign in instead.")
            if conn.execute("SELECT 1 FROM businesses WHERE name=? COLLATE NOCASE",
                            (business_name,)).fetchone():
                raise HTTPException(400, "A shop with that name already exists.")
            owner_role = conn.execute(
                "SELECT id FROM roles WHERE name='business_owner'").fetchone()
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
                    (username, hashed, display_name,
                     owner_role["id"], business_id, shop_now()))
            except Exception:
                raise HTTPException(400, "That username is not available — "
                                         "pick another.")
            audit_log(conn, user_cur.lastrowid, "create", "business", business_id,
                      {"name": business_name, "source": "signup"})
            audit_log(conn, user_cur.lastrowid, "create", "user",
                      user_cur.lastrowid,
                      {"username": username, "role": "business_owner", "source": "signup"})
        set_setting(conn, _code_setting(business_id), stored)
        accounts.push(user_cur.lastrowid)
        token = create_session(user_cur.lastrowid)
        response.set_cookie(
            COOKIE_NAME, token, max_age=SESSION_DAYS * 86400, path="/",
            httponly=True, samesite="lax",
            secure=bool(request) and request.url.scheme == "https")
        return {"ok": True, "token": token, "recovery_code": recovery,
                "user": {"id": user_cur.lastrowid, "username": username,
                         "display_name": display_name,
                         "business_id": business_id, "role": "owner", "rank": "business_owner"}}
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
            "role": role_of(user), "rank": rank_of(user)}
