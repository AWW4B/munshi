"""Two small databases: Core (identity) and Logs (metadata).

On the server these are the two Oracle Autonomous Databases and the tables already in
them (the app account cannot change structure). Without UPOS_ORACLE=1, local SQLite files
with the same tables are used, for development.
"""
import contextlib
import os
import sqlite3
import threading

CORE_TABLES = """
CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER, applied_at REAL);
CREATE TABLE IF NOT EXISTS tenants(id TEXT PRIMARY KEY, name TEXT NOT NULL, plan TEXT NOT NULL,
  monthly_query_quota INTEGER NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS shops(id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL REFERENCES tenants(id),
  name TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS agents(id TEXT PRIMARY KEY, shop_id TEXT NOT NULL REFERENCES shops(id),
  token_hash TEXT NOT NULL UNIQUE, status TEXT NOT NULL, last_seen REAL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS dev_users(id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('dev_viewer','dev_analyst','dev_admin')),
  active INTEGER NOT NULL, failed_logins INTEGER NOT NULL, locked_until REAL NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS dev_sessions(token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL,
  created_at REAL NOT NULL, expires_at REAL NOT NULL, revoked INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS dev_settings("key" TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS dev_audit(id INTEGER PRIMARY KEY, actor_id TEXT, action TEXT NOT NULL,
  target TEXT, created_at REAL NOT NULL);
"""
LOGS_TABLES = """
CREATE TABLE IF NOT EXISTS ai_calls(id INTEGER PRIMARY KEY, request_id TEXT, created_at REAL NOT NULL,
  component TEXT NOT NULL, provider TEXT, model TEXT, status TEXT NOT NULL, input_tokens INTEGER,
  output_tokens INTEGER, total_ms INTEGER, cost_usd REAL);
CREATE TABLE IF NOT EXISTS agent_events(id INTEGER PRIMARY KEY, created_at REAL NOT NULL, agent_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL, shop_id TEXT NOT NULL, severity TEXT NOT NULL, event TEXT);
"""


class _Queries:
    def all(self, sql, **params):
        with self.cursor() as cursor:
            cursor.execute(sql, params)
            names = [d[0].lower() for d in cursor.description]
            return [dict(zip(names, row)) for row in cursor.fetchall()]

    def one(self, sql, **params):
        rows = self.all(sql, **params)
        return rows[0] if rows else None

    def run(self, sql, **params):
        with self.cursor() as cursor:
            cursor.execute(sql, params)


class _Bound(_Queries):
    """Statements inside one transaction."""

    def __init__(self, conn):
        self.conn = conn

    @contextlib.contextmanager
    def cursor(self):
        cursor = self.conn.cursor()
        try:
            yield cursor
        finally:
            cursor.close()


class Database(_Queries):
    def __init__(self, kind):
        self.kind, self.pool, self.lock = kind, None, threading.Lock()

    def _open(self):
        if os.environ.get("UPOS_ORACLE") != "1":
            folder = os.environ.get("UPOS_DEV_DIR", os.path.join(os.path.dirname(__file__), "dev-data"))
            os.makedirs(folder, exist_ok=True)
            conn = sqlite3.connect(os.path.join(folder, f"{self.kind}.db"), timeout=15)
            conn.executescript(CORE_TABLES if self.kind == "core" else LOGS_TABLES)
            return conn, conn.close
        import oracledb
        oracledb.defaults.fetch_lobs = False  # large text arrives as str
        with self.lock:
            if self.pool is None:
                k, e = self.kind.upper(), os.environ
                schema = e[f"UPOS_ORACLE_{k}_SCHEMA"]
                if not schema.replace("_", "").isalnum():
                    raise RuntimeError("Invalid schema name")

                def session(conn, _tag):
                    conn.cursor().execute(f"ALTER SESSION SET CURRENT_SCHEMA = {schema}")

                self.pool = oracledb.create_pool(
                    user=e[f"UPOS_ORACLE_{k}_USER"], password=e[f"UPOS_ORACLE_{k}_PASSWORD"],
                    dsn=e[f"UPOS_ORACLE_{k}_DSN"], config_dir=e[f"UPOS_ORACLE_{k}_WALLET_DIR"],
                    wallet_location=e[f"UPOS_ORACLE_{k}_WALLET_DIR"],
                    wallet_password=e[f"UPOS_ORACLE_{k}_WALLET_PASSWORD"],
                    min=1, max=3, session_callback=session,
                    getmode=oracledb.POOL_GETMODE_TIMEDWAIT, wait_timeout=8000)
        conn = self.pool.acquire()
        conn.call_timeout = 15000
        return conn, conn.close

    @contextlib.contextmanager
    def tx(self):
        conn, close = self._open()
        try:
            yield _Bound(conn)
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            close()

    @contextlib.contextmanager
    def cursor(self):
        with self.tx() as bound, bound.cursor() as cursor:
            yield cursor


core, logs = Database("core"), Database("logs")
