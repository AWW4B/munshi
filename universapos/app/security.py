"""Authentication, sessions and authorization.

Sessions are opaque random tokens stored server-side. They are accepted from
the Authorization header (API clients / tests) and from an HttpOnly cookie
(browsers). Tokens are never accepted from query strings — URLs end up in
logs and browser history.
"""
import hashlib
import hmac
import os
import secrets
import threading
import time
import datetime as dt

from .db import connect, utcnow

SESSION_DAYS = 7
COOKIE_NAME = "munshi_session"
# Higher outranks lower. People may only create, change or switch off ranks below their own.
# business_owner is the shop's first account; it does everything an owner does and also manages the owners.
RANK = {"cashier": 1, "manager": 2, "owner": 3, "business_owner": 4, "superadmin": 5}


def _session_key(token: str) -> str:
    """Only a SHA-256 digest is persisted; exported DBs cannot hijack sessions."""
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()

# PBKDF2 iteration count for NEW hashes. Existing hashes carry their own
# iteration count, so raising this does not break old passwords.
PBKDF2_ITERATIONS = 600_000


# Longer than any person types, short enough that nobody can make the server hash megabytes.
MAX_USERNAME = 64
MAX_PASSWORD = 128
_MAX_CHECKED = 1024  # passwords set before the limit still work up to this length


def too_long(username: str = "", password: str = "", *names) -> str:
    """Why these values are refused for length, or "" when they are fine."""
    if len(str(username)) > MAX_USERNAME:
        return f"A username can have at most {MAX_USERNAME} characters."
    if len(str(password)) > MAX_PASSWORD:
        return f"A password can have at most {MAX_PASSWORD} characters."
    if any(len(str(n or "")) > 120 for n in names):
        return "A name can have at most 120 characters."
    return ""


def hash_password(password: str) -> str:
    if len(password) > _MAX_CHECKED:
        raise ValueError("Password is too long.")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ITERATIONS
    )
    return f"pbkdf2${PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    if not isinstance(password, str) or len(password) > _MAX_CHECKED:
        return False
    try:
        parts = stored.split("$")
        if len(parts) == 3:            # legacy format (fixed 200k iterations)
            _, salt, digest = parts
            iterations = 200_000
        else:
            _, iterations, salt, digest = parts
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), int(iterations)
        )
        return hmac.compare_digest(candidate.hex(), digest)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Login rate limiting (progressive lockout), per username+IP.
# In-memory on purpose: it protects this single-process app and resets on
# restart. Failure records never contain the attempted password.
# ---------------------------------------------------------------------------
_LOGIN_MAX_FAILURES = 5
_LOGIN_WINDOW = 15 * 60          # failures older than this are forgotten
_LOGIN_LOCK = 5 * 60             # lockout period once the limit is hit
_login_lock = threading.Lock()
_login_failures: dict = {}       # key -> [count, last_failure_ts, locked_until]


def login_blocked(key: str) -> int:
    """Seconds remaining in lockout for this key, or 0 if allowed."""
    now = time.time()
    with _login_lock:
        entry = _login_failures.get(key)
        if not entry:
            return 0
        _count, last, locked_until = entry
        if locked_until and locked_until > now:
            return int(locked_until - now)
        return 0


def record_login_failure(key: str):
    now = time.time()
    with _login_lock:
        entry = _login_failures.get(key)
        if entry and now - entry[1] > _LOGIN_WINDOW:
            entry = None                      # window expired, start fresh
        count = (entry[0] if entry else 0) + 1
        locked_until = now + _LOGIN_LOCK if count >= _LOGIN_MAX_FAILURES else 0
        _login_failures[key] = [count, now, locked_until]


def record_login_success(key: str):
    with _login_lock:
        _login_failures.pop(key, None)


def may_sign_in(role: str) -> bool:
    """Platform roles never see shop data, so they cannot sign in on a shop computer."""
    return not (role == "superadmin" and os.environ.get("POS_LOCAL"))


def create_session(user_id: int) -> str:
    token = secrets.token_hex(32)
    conn = connect()
    try:
        expires = (
            dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=SESSION_DAYS)
        ).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "INSERT INTO sessions(token, user_id, created_at, expires_at) VALUES(?,?,?,?)",
            (_session_key(token), user_id, utcnow(), expires),
        )
        conn.commit()
    finally:
        conn.close()
    return token


def touch_session(token: str):
    """Sliding renewal: extend the session when past half its lifetime."""
    key = _session_key(token)
    conn = connect()
    try:
        row = conn.execute(
            "SELECT expires_at FROM sessions WHERE token=?", (key,)).fetchone()
        if not row:
            return
        exp = dt.datetime.strptime(row["expires_at"], "%Y-%m-%d %H:%M:%S")
        half = dt.timedelta(days=SESSION_DAYS / 2)
        if exp - dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) < half:
            renewed = (dt.datetime.now(dt.timezone.utc)
                       + dt.timedelta(days=SESSION_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
            conn.execute("UPDATE sessions SET expires_at=? WHERE token=?",
                         (renewed, key))
            conn.commit()
    except Exception:
        pass
    finally:
        conn.close()


def destroy_session(token: str):
    conn = connect()
    try:
        conn.execute("DELETE FROM sessions WHERE token=?", (_session_key(token),))
        conn.commit()
    finally:
        conn.close()


def destroy_user_sessions(user_id: int):
    """Revoke every session of a user (used after password changes)."""
    conn = connect()
    try:
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        conn.commit()
    finally:
        conn.close()


def user_for_token(token: str):
    """Return the active user row for a session token, or None."""
    if not token:
        return None
    conn = connect()
    try:
        row = conn.execute(
            "SELECT u.*, r.name AS role_name FROM sessions s JOIN users u ON u.id = s.user_id "
            "LEFT JOIN roles r ON r.id = u.role_id "
            "WHERE s.token=? AND u.is_active=1 AND s.expires_at > ?",
            (_session_key(token), utcnow()),
        ).fetchone()
        if not row or not may_sign_in(row["role_name"]):
            return None
        # Logout needs the caller's raw token; the database never contains it.
        user = dict(row)
        user["session_token"] = token
        return user
    finally:
        conn.close()


class AuthError(Exception):
    pass


class PermissionError403(Exception):
    pass


def get_current_user(request):
    """FastAPI dependency. Attach via Depends(get_current_user)."""
    auth = request.headers.get("Authorization", "")
    token = auth[7:] if auth.startswith("Bearer ") else ""
    if not token:
        token = request.cookies.get(COOKIE_NAME, "")
    user = user_for_token(token)
    if not user:
        raise AuthError("Not signed in")
    touch_session(token)
    return user


def role_of(user) -> str:
    """What this person may do. A Business Owner has every Owner permission, so both answer "owner";
    use rank_of() where the difference matters (managing staff)."""
    name = rank_of(user)
    return "owner" if name == "business_owner" else name


def rank_of(user) -> str:
    conn = connect()
    try:
        row = conn.execute("SELECT name FROM roles WHERE id=?", (user["role_id"],)).fetchone()
        return row["name"] if row else "cashier"
    finally:
        conn.close()


def require_owner(user):
    if role_of(user) != "owner":
        raise PermissionError403("Only the Owner can do this")
