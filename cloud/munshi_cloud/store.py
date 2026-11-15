"""Cloud control-plane storage: tenants, shops, users, sessions, agents, query log, audit.

SQLite in WAL mode keeps the pilot to a single process with no external services.
All SQL is parameterised. Moving to PostgreSQL for multi-instance deployment means
replacing this module only; callers use its methods, never raw SQL.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager

from .security import hash_token, new_enrollment_code, new_token

SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, plan TEXT NOT NULL DEFAULT 'pilot',
    monthly_query_quota INTEGER NOT NULL DEFAULT 1000, status TEXT NOT NULL DEFAULT 'active', created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS shops (
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id), name TEXT NOT NULL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS shops_tenant ON shops(tenant_id);
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, tenant_id TEXT REFERENCES tenants(id), username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('staff','owner','accountant','viewer')),
    active INTEGER NOT NULL DEFAULT 1, failed_logins INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0,
    created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), created_at REAL NOT NULL,
    expires_at REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS enrollment_codes (
    code_hash TEXT PRIMARY KEY, shop_id TEXT NOT NULL REFERENCES shops(id), expires_at REAL NOT NULL, used_at REAL);
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY, shop_id TEXT NOT NULL UNIQUE REFERENCES shops(id), token_hash TEXT NOT NULL,
    pending_token_hash TEXT, status TEXT NOT NULL DEFAULT 'active', version TEXT, last_seen REAL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS query_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT NOT NULL, shop_id TEXT NOT NULL, user_id TEXT NOT NULL,
    question TEXT NOT NULL, route TEXT NOT NULL, spec TEXT, status TEXT NOT NULL, row_count INTEGER,
    elapsed_ms INTEGER, model TEXT, error TEXT, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS query_log_tenant_time ON query_log(tenant_id, created_at, status);
CREATE INDEX IF NOT EXISTS query_log_user_time ON query_log(user_id, created_at);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id TEXT, tenant_id TEXT, action TEXT NOT NULL,
    detail TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TABLE IF NOT EXISTS pos_discovery_permissions (
    tenant_id TEXT PRIMARY KEY REFERENCES tenants(id), allowed INTEGER NOT NULL DEFAULT 0,
    scope TEXT NOT NULL DEFAULT 'schema_only', granted_by TEXT, granted_at REAL,
    revoked_by TEXT, revoked_at REAL, note TEXT NOT NULL DEFAULT '');
"""


SCHEMA_MIGRATIONS = """
CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at REAL NOT NULL);
"""


def _rebuild_users_with_salesman(conn: sqlite3.Connection) -> None:
    """SQLite cannot alter a CHECK constraint, so use its documented 12-step rebuild (create, copy, drop, rename)."""
    conn.execute(
        """CREATE TABLE users_new (
            id TEXT PRIMARY KEY, tenant_id TEXT REFERENCES tenants(id), username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('staff','owner','accountant','salesman','viewer')),
            active INTEGER NOT NULL DEFAULT 1, failed_logins INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0,
            created_at REAL NOT NULL)"""
    )
    conn.execute(
        "INSERT INTO users_new (id, tenant_id, username, password_hash, role, active, failed_logins, locked_until, created_at) "
        "SELECT id, tenant_id, username, password_hash, role, active, failed_logins, locked_until, created_at FROM users"
    )
    conn.execute("DROP TABLE users")
    conn.execute("ALTER TABLE users_new RENAME TO users")


def _add_user_profile_columns(conn: sqlite3.Connection) -> None:
    existing = {row[1] for row in conn.execute("PRAGMA table_info(users)")}
    for column in ("phone", "display_name"):
        if column not in existing:
            conn.execute(f"ALTER TABLE users ADD COLUMN {column} TEXT")


# (version, steps). A step list is a list of SQL statements or one callable taking the connection. Never edit an applied migration.
MIGRATIONS: list[tuple[int, object]] = [
    (1, _rebuild_users_with_salesman),
    (2, _add_user_profile_columns),
]

ENROLLMENT_TTL_S = 24 * 3600
SESSION_TTL_S = 7 * 24 * 3600
MAX_FAILED_LOGINS = 5
LOCKOUT_S = 15 * 60


class Store:
    def __init__(self, path: str):
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)
        self._conn.executescript(SCHEMA_MIGRATIONS)
        self.migrate(MIGRATIONS)

    def extend(self, schema: str) -> None:
        """Let feature modules (telemetry, memory, shop records) add their own tables to the same database. Idempotent."""
        with self._lock:
            self._conn.executescript(schema)

    def migrate(self, migrations) -> list[int]:
        """Apply each migration that has not been recorded, in ascending order, each in its own transaction.

        A failing migration rolls back completely and leaves no version row, so it is retried on the next start.
        Foreign keys are switched off around each one (required by SQLite's table-rebuild procedure) and the result
        is checked with foreign_key_check before it commits.
        """
        applied_now = []
        with self._lock:
            done = {row[0] for row in self._conn.execute("SELECT version FROM schema_migrations")}
            for version, steps in sorted(migrations, key=lambda m: m[0]):
                if version in done:
                    continue
                self._conn.execute("PRAGMA foreign_keys=OFF")
                try:
                    self._conn.execute("BEGIN IMMEDIATE")
                    try:
                        if callable(steps):
                            steps(self._conn)
                        else:
                            for statement in steps:
                                self._conn.execute(statement)
                        if self._conn.execute("PRAGMA foreign_key_check").fetchall():
                            raise sqlite3.IntegrityError(f"migration {version} left dangling foreign keys")
                        self._conn.execute("INSERT INTO schema_migrations VALUES (?, ?)", (version, time.time()))
                        self._conn.execute("COMMIT")
                    except BaseException:
                        self._conn.execute("ROLLBACK")
                        raise
                finally:
                    self._conn.execute("PRAGMA foreign_keys=ON")
                applied_now.append(version)
        return applied_now

    @contextmanager
    def _tx(self):
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def _one(self, sql: str, params=()) -> dict | None:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row else None

    def _all(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    # Tenants and shops
    def create_tenant(self, name: str, plan: str = "pilot", quota: int = 1000) -> dict:
        tenant = {"id": _id(), "name": name, "plan": plan, "monthly_query_quota": quota, "status": "active", "created_at": time.time()}
        with self._tx() as c:
            c.execute("INSERT INTO tenants VALUES (:id,:name,:plan,:monthly_query_quota,:status,:created_at)", tenant)
        return tenant

    def get_tenant(self, tenant_id: str) -> dict | None:
        return self._one("SELECT * FROM tenants WHERE id = ?", (tenant_id,))

    def list_tenants(self) -> list[dict]:
        """Tenants with their shops and users, in three queries."""
        tenants = self._all("SELECT * FROM tenants ORDER BY created_at DESC")
        by_id = {t["id"]: {**t, "shops": [], "users": []} for t in tenants}
        for shop in self._all("SELECT * FROM shops ORDER BY created_at"):
            by_id[shop["tenant_id"]]["shops"].append(shop)
        for user in self._all("SELECT id, tenant_id, username, role, active, created_at FROM users WHERE tenant_id IS NOT NULL ORDER BY created_at"):
            by_id[user["tenant_id"]]["users"].append(user)
        return list(by_id.values())

    def set_tenant_status(self, tenant_id: str, status: str) -> None:
        with self._tx() as c:
            c.execute("UPDATE tenants SET status = ? WHERE id = ?", (status, tenant_id))

    def create_shop(self, tenant_id: str, name: str) -> dict:
        shop = {"id": _id(), "tenant_id": tenant_id, "name": name, "created_at": time.time()}
        with self._tx() as c:
            c.execute("INSERT INTO shops VALUES (:id,:tenant_id,:name,:created_at)", shop)
        return shop

    def get_shop(self, shop_id: str) -> dict | None:
        return self._one("SELECT * FROM shops WHERE id = ?", (shop_id,))

    def shops_for_tenant(self, tenant_id: str) -> list[dict]:
        return self._all("SELECT * FROM shops WHERE tenant_id = ? ORDER BY created_at", (tenant_id,))

    # Users and sessions
    def create_user(self, tenant_id: str | None, username: str, password_hash: str, role: str) -> dict:
        user = {"id": _id(), "tenant_id": tenant_id, "username": username, "role": role, "created_at": time.time()}
        with self._tx() as c:
            c.execute(
                "INSERT INTO users (id, tenant_id, username, password_hash, role, created_at) VALUES (?,?,?,?,?,?)",
                (user["id"], tenant_id, username, password_hash, role, user["created_at"]),
            )
        return user

    def user_by_username(self, username: str) -> dict | None:
        return self._one("SELECT * FROM users WHERE username = ?", (username,))

    def record_login_failure(self, user_id: str) -> None:
        with self._tx() as c:
            c.execute(
                """UPDATE users SET failed_logins = failed_logins + 1,
                   locked_until = CASE WHEN failed_logins + 1 >= ? THEN ? ELSE locked_until END WHERE id = ?""",
                (MAX_FAILED_LOGINS, time.time() + LOCKOUT_S, user_id),
            )

    def create_session(self, user_id: str) -> str:
        token, now = new_token(), time.time()
        with self._tx() as c:
            c.execute("UPDATE users SET failed_logins = 0, locked_until = 0 WHERE id = ?", (user_id,))
            c.execute("INSERT INTO sessions VALUES (?,?,?,?,0)", (hash_token(token), user_id, now, now + SESSION_TTL_S))
        return token

    def session_user(self, token: str) -> dict | None:
        return self._one(
            """SELECT u.id, u.tenant_id, u.username, u.role FROM sessions s JOIN users u ON u.id = s.user_id
               LEFT JOIN tenants t ON t.id = u.tenant_id
               WHERE s.token_hash = ? AND s.revoked = 0 AND s.expires_at > ? AND u.active = 1
                 AND (u.tenant_id IS NULL OR t.status = 'active')""",
            (hash_token(token), time.time()),
        )

    def revoke_session(self, token: str) -> None:
        with self._tx() as c:
            c.execute("UPDATE sessions SET revoked = 1 WHERE token_hash = ?", (hash_token(token),))

    def set_user_active(self, user_id: str, active: bool) -> None:
        with self._tx() as c:
            c.execute("UPDATE users SET active = ? WHERE id = ?", (int(active), user_id))
            if not active:
                c.execute("UPDATE sessions SET revoked = 1 WHERE user_id = ?", (user_id,))

    def set_user_profile(self, user_id: str, phone: str | None, display_name: str | None) -> None:
        with self._tx() as c:
            c.execute("UPDATE users SET phone = ?, display_name = ? WHERE id = ?", (phone, display_name, user_id))

    def tenant_users(self, tenant_id: str) -> list[dict]:
        """Users of one tenant with when they last signed in. Never includes password hashes."""
        return self._all(
            """SELECT u.id, u.username, u.display_name, u.phone, u.role, u.active, u.created_at,
                      (SELECT MAX(s.created_at) FROM sessions s WHERE s.user_id = u.id) AS last_active
               FROM users u WHERE u.tenant_id = ? ORDER BY u.created_at""", (tenant_id,))

    def get_user(self, user_id: str) -> dict | None:
        return self._one("SELECT id, tenant_id, username, role, active FROM users WHERE id = ?", (user_id,))

    # Agents
    def create_enrollment_code(self, shop_id: str) -> str:
        code = new_enrollment_code()
        with self._tx() as c:
            c.execute("INSERT INTO enrollment_codes VALUES (?,?,?,NULL)", (hash_token(code), shop_id, time.time() + ENROLLMENT_TTL_S))
        return code

    def enroll_agent(self, code: str, version: str) -> tuple[dict, str] | None:
        """Consume a one-time code and (re)issue the shop's agent identity. Returns (agent, token)."""
        token, now, code_hash = new_token(), time.time(), hash_token(code.strip().upper())
        with self._tx() as c:
            row = c.execute(
                "SELECT shop_id FROM enrollment_codes WHERE code_hash = ? AND used_at IS NULL AND expires_at > ?", (code_hash, now)
            ).fetchone()
            if row is None:
                return None
            c.execute("UPDATE enrollment_codes SET used_at = ? WHERE code_hash = ?", (now, code_hash))
            agent = {"id": _id(), "shop_id": row["shop_id"]}
            c.execute("DELETE FROM agents WHERE shop_id = ?", (row["shop_id"],))
            c.execute(
                "INSERT INTO agents (id, shop_id, token_hash, status, version, created_at) VALUES (?,?,?,'active',?,?)",
                (agent["id"], row["shop_id"], hash_token(token), version, now),
            )
        return agent, token

    def authenticate_agent(self, agent_id: str, token: str) -> dict | None:
        agent = self._one(
            """SELECT a.*, s.tenant_id, t.status AS tenant_status FROM agents a JOIN shops s ON s.id = a.shop_id
               JOIN tenants t ON t.id = s.tenant_id WHERE a.id = ?""",
            (agent_id,),
        )
        if agent is None:
            return None
        token_hash = hash_token(token)
        if token_hash == agent["pending_token_hash"]:
            self.confirm_token_rotation(agent_id)
        elif token_hash != agent["token_hash"]:
            return None
        return agent

    def begin_token_rotation(self, agent_id: str) -> str:
        token = new_token()
        with self._tx() as c:
            c.execute("UPDATE agents SET pending_token_hash = ? WHERE id = ?", (hash_token(token), agent_id))
        return token

    def confirm_token_rotation(self, agent_id: str) -> None:
        with self._tx() as c:
            c.execute(
                "UPDATE agents SET token_hash = pending_token_hash, pending_token_hash = NULL WHERE id = ? AND pending_token_hash IS NOT NULL",
                (agent_id,),
            )

    def set_agent_status(self, agent_id: str, status: str) -> None:
        with self._tx() as c:
            c.execute("UPDATE agents SET status = ? WHERE id = ?", (status, agent_id))

    def touch_agent(self, agent_id: str, version: str) -> None:
        with self._tx() as c:
            c.execute("UPDATE agents SET last_seen = ?, version = ? WHERE id = ?", (time.time(), version, agent_id))

    def get_agent(self, agent_id: str) -> dict | None:
        return self._one("SELECT id, shop_id, status, version, last_seen FROM agents WHERE id = ?", (agent_id,))

    def agent_ids_for_tenant(self, tenant_id: str) -> list[str]:
        rows = self._all("SELECT a.id FROM agents a JOIN shops s ON s.id = a.shop_id WHERE s.tenant_id = ?", (tenant_id,))
        return [r["id"] for r in rows]

    def list_agents(self) -> list[dict]:
        return self._all(
            """SELECT a.id, a.shop_id, a.status, a.version, a.last_seen, s.name AS shop_name, t.id AS tenant_id, t.name AS tenant_name
               FROM agents a JOIN shops s ON s.id = a.shop_id JOIN tenants t ON t.id = s.tenant_id ORDER BY t.name"""
        )

    # Queries, usage and audit
    def log_query(self, **entry) -> None:
        entry.setdefault("created_at", time.time())
        if isinstance(entry.get("spec"), dict):
            entry["spec"] = json.dumps(entry["spec"])
        cols = ["tenant_id", "shop_id", "user_id", "question", "route", "spec", "status", "row_count", "elapsed_ms", "model", "error", "created_at"]
        with self._tx() as c:
            c.execute(f"INSERT INTO query_log ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [entry.get(k) for k in cols])

    def query_history(self, user_id: str, limit: int = 20) -> list[dict]:
        return self._all(
            "SELECT question, route, spec, status, row_count, created_at FROM query_log WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )

    def queries_this_month(self, tenant_id: str) -> int:
        row = self._one("SELECT COUNT(*) AS n FROM query_log WHERE tenant_id = ? AND created_at >= ? AND status = 'ok'", (tenant_id, _month_start()))
        return row["n"]

    def usage_report(self) -> list[dict]:
        return self._all(
            """SELECT t.id AS tenant_id, t.name, t.plan, t.monthly_query_quota,
                      COUNT(q.id) AS queries, SUM(q.status = 'ok') AS ok, SUM(q.status != 'ok') AS failed,
                      SUM(q.route = 'llm') AS llm_queries, CAST(AVG(q.elapsed_ms) AS INTEGER) AS avg_ms
               FROM tenants t LEFT JOIN query_log q ON q.tenant_id = t.id AND q.created_at >= ?
               GROUP BY t.id ORDER BY t.name""",
            (_month_start(),),
        )

    def pos_discovery_permission(self, tenant_id: str) -> dict:
        row = self._one("SELECT * FROM pos_discovery_permissions WHERE tenant_id = ?", (tenant_id,))
        if row is None:
            return {"tenant_id": tenant_id, "allowed": False, "scope": "schema_only", "granted_by": None, "granted_at": None, "revoked_by": None, "revoked_at": None, "note": ""}
        return {**row, "allowed": bool(row["allowed"])}

    def grant_pos_discovery(self, tenant_id: str, user_id: str, note: str = "") -> dict:
        now = time.time()
        with self._tx() as c:
            c.execute(
                """INSERT INTO pos_discovery_permissions (tenant_id, allowed, scope, granted_by, granted_at, revoked_by, revoked_at, note)
                   VALUES (?, 1, 'schema_only', ?, ?, NULL, NULL, ?)
                   ON CONFLICT(tenant_id) DO UPDATE SET allowed = 1, scope = 'schema_only',
                     granted_by = excluded.granted_by, granted_at = excluded.granted_at,
                     revoked_by = NULL, revoked_at = NULL, note = excluded.note""",
                (tenant_id, user_id, now, note[:500]),
            )
        return self.pos_discovery_permission(tenant_id)

    def revoke_pos_discovery(self, tenant_id: str, user_id: str) -> dict:
        now = time.time()
        with self._tx() as c:
            c.execute(
                """INSERT INTO pos_discovery_permissions (tenant_id, allowed, scope, revoked_by, revoked_at, note)
                   VALUES (?, 0, 'schema_only', ?, ?, '')
                   ON CONFLICT(tenant_id) DO UPDATE SET allowed = 0, scope = 'schema_only',
                     revoked_by = excluded.revoked_by, revoked_at = excluded.revoked_at""",
                (tenant_id, user_id, now),
            )
        return self.pos_discovery_permission(tenant_id)

    def audit(self, action: str, detail: dict, actor_id: str | None = None, tenant_id: str | None = None) -> None:
        with self._tx() as c:
            c.execute(
                "INSERT INTO audit_log (actor_id, tenant_id, action, detail, created_at) VALUES (?,?,?,?,?)",
                (actor_id, tenant_id, action, json.dumps(detail), time.time()),
            )

    def audit_entries(self, limit: int = 100) -> list[dict]:
        return self._all("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))


def _month_start() -> float:
    """Epoch seconds at local midnight on the first day of the current month."""
    year, month = time.localtime()[:2]
    return time.mktime((year, month, 1, 0, 0, 0, 0, 0, -1))


def _id() -> str:
    return uuid.uuid4().hex
