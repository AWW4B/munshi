"""UniversaPOS database layer.

Local-first SQLite storage:
- The core schema is FIXED and versioned (schema_migrations). Owners can never
  restructure it through the app.
- The custom layer (Business Builder tables `cx_*` and extension-field tables
  `cf_*`) lives in separate generated tables. The core schema is never altered.
"""
import os
import re
import secrets
import sqlite3
import datetime as dt
from pathlib import Path

from . import localtime

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("POS_DATA_DIR", str(APP_DIR / "data")))
DB_PATH = DATA_DIR / "universapos.db"
BACKUP_DIR = DATA_DIR / "backups"
FILES_DIR = DATA_DIR / "files"

# ---------------------------------------------------------------------------
# Database backend selection.
#
#   POS_DB=sqlite    (default) local file, zero configuration
#   POS_DB=mysql     needs `pip install pymysql` + MySQL 8+/MariaDB server
#   POS_DB=postgres  needs `pip install psycopg2-binary` + a running server
#
# Plus POS_DB_HOST / POS_DB_PORT / POS_DB_USER / POS_DB_PASSWORD / POS_DB_NAME.
#
# Application SQL is written SQLite-style: `?` placeholders, double-quoted
# identifiers, `INSERT OR IGNORE`, `INTEGER PRIMARY KEY AUTOINCREMENT`. The
# connection wrapper below translates it per backend, so no other module
# needs backend-specific SQL.
# ---------------------------------------------------------------------------
BACKEND = os.environ.get("POS_DB", "sqlite").strip().lower()
if BACKEND not in ("sqlite", "mysql", "postgres"):
    BACKEND = "sqlite"

# Tables whose INSERT statements do not have an identity column to return.
# PostgreSQL must not blindly append RETURNING id to settings/counter writes.
_RETURNLESS_TABLES = {"settings", "tenant_settings", "counters", "schema_migrations"}


def _native_placeholders(sql: str) -> str:
    """Convert '?' markers without changing quoted SQL text or identifiers."""
    out, quote = [], None
    for char in sql:
        if quote:
            out.append(char)
            if char == quote:
                quote = None
        elif char in ("'", '"', "`"):
            quote = char
            out.append(char)
        elif char == "?":
            out.append("%s")
        else:
            out.append(char)
    return "".join(out)


def utcnow() -> str:
    """For machine deadlines such as session expiry."""
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def shop_now() -> str:
    """For records people read: the shop's own time on a Shop PC, UTC on a shared server."""
    zone = None if os.environ.get("POS_LOCAL") else dt.timezone.utc
    return dt.datetime.now(zone).strftime("%Y-%m-%d %H:%M:%S")


def _translate_sql(sql: str) -> str:
    """Rewrite SQLite-flavoured SQL for the active backend."""
    if BACKEND == "sqlite":
        return sql
    if re.search(r"INSERT\s+OR\s+IGNORE\s+INTO", sql, re.I):
        if BACKEND == "mysql":
            sql = re.sub(r"INSERT\s+OR\s+IGNORE\s+INTO", "INSERT IGNORE INTO",
                         sql, flags=re.I)
        else:
            sql = re.sub(r"INSERT\s+OR\s+IGNORE\s+INTO", "INSERT INTO",
                         sql, flags=re.I)
            sql = sql.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
    sql = sql.replace(" COLLATE NOCASE", "")
    if BACKEND == "mysql":
        sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT",
                          "INTEGER PRIMARY KEY AUTO_INCREMENT")
        sql = re.sub(r"CAST\((.*?)\s+AS\s+TEXT\)",
                     lambda m: f"CAST({m.group(1)} AS CHAR)", sql, flags=re.I)
        if (re.match(r"\s*CREATE\s+TABLE\b", sql, re.I)
                and "ENGINE=" not in sql.upper()):
            sql = (sql.rstrip().rstrip(";")
                   + " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4")
    else:  # postgres
        sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT",
                          "SERIAL PRIMARY KEY")
    return sql


class Row(dict):
    """Dict row that also allows positional access (row[0]), like sqlite3.Row."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(dict.values(self))[key]
        return dict.__getitem__(self, key)


class _Cursor:
    """Cursor wrapper: `?` -> `%s`, dict rows, emulated lastrowid on postgres."""

    def __init__(self, cur, backend):
        self._cur = cur
        self._backend = backend
        self.lastrowid = None

    def execute(self, sql, params=()):
        sql = _translate_sql(sql)
        if self._backend == "mysql":
            m = re.match(
                r'\s*CREATE INDEX (?:IF NOT EXISTS )+"?(\w+)"?\s+ON\s+"?(\w+)"?',
                sql, re.I)
            if m:  # MySQL has no CREATE INDEX IF NOT EXISTS
                self._cur.execute(
                    "SELECT COUNT(*) FROM information_schema.statistics "
                    "WHERE table_schema=DATABASE() AND table_name=%s "
                    "AND index_name=%s", (m.group(2), m.group(1)))
                if self._cur.fetchone()[0]:
                    return self
                sql = re.sub(r"CREATE INDEX IF NOT EXISTS", "CREATE INDEX",
                             sql, flags=re.I)
        params = tuple(params)
        if self._backend != "sqlite":
            sql = _native_placeholders(sql)
        insert = re.match(r'\s*INSERT\s+(?:OR\s+IGNORE\s+)?INTO\s+"?(\w+)',
                          sql, re.I)
        if (self._backend == "postgres" and insert
                and insert.group(1).lower() not in _RETURNLESS_TABLES
                and "RETURNING" not in sql.upper()):
            cur = self._cur.execute(sql.rstrip().rstrip(";") + " RETURNING id",
                                    params)
            row = cur.fetchone()
            self.lastrowid = row[0] if row else None
            return self
        cur = self._cur.execute(sql, params)
        self.lastrowid = getattr(cur, "lastrowid", None)
        return self

    def _wrap(self, rows):
        if rows is None:
            return None
        cols = [d[0] for d in self._cur.description or []]
        return [Row(zip(cols, r)) for r in rows]

    def fetchone(self):
        r = self._cur.fetchone()
        return self._wrap([r])[0] if r is not None else None

    def fetchall(self):
        return self._wrap(self._cur.fetchall())

    def __iter__(self):
        def gen():
            while True:
                r = self._cur.fetchone()
                if r is None:
                    break
                yield self._wrap([r])[0]
        return gen()

    def __getattr__(self, name):
        return getattr(self._cur, name)


class _BackendConn:
    """Connection wrapper exposing conn.execute() like sqlite3 does."""

    def __init__(self, raw, backend):
        self._raw = raw
        self._backend = backend

    def execute(self, sql, params=()):
        cur = _Cursor(self._raw.cursor(), self._backend)
        cur.execute(sql, params)
        return cur

    def commit(self):
        self._raw.commit()

    def rollback(self):
        self._raw.rollback()

    def close(self):
        try:
            self._raw.close()
        except Exception:
            pass

    def __getattr__(self, name):
        return getattr(self._raw, name)


def connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    if BACKEND == "sqlite":
        # One connection per request, used serially (FastAPI may hand it
        # between threadpool threads), so check_same_thread=False is safe.
        conn = sqlite3.connect(str(DB_PATH), timeout=30, isolation_level=None,
                               check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        return conn
    if BACKEND == "mysql":
        try:
            import pymysql
        except ImportError:
            raise RuntimeError(
                "POS_DB=mysql requires the pymysql package: "
                ".venv/bin/pip install pymysql")
        raw = pymysql.connect(
            host=os.environ.get("POS_DB_HOST", "127.0.0.1"),
            port=int(os.environ.get("POS_DB_PORT", "3306")),
            user=os.environ.get("POS_DB_USER", "root"),
            password=os.environ.get("POS_DB_PASSWORD", ""),
            database=os.environ.get("POS_DB_NAME", "universapos"),
            charset="utf8mb4", autocommit=False)
        with raw.cursor() as c:
            # ANSI_QUOTES makes "identifier" double quotes behave like SQLite.
            c.execute("SET SESSION sql_mode='ANSI_QUOTES,"
                      "STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION'")
        return _BackendConn(raw, "mysql")
    # postgres
    try:
        import psycopg2
    except ImportError:
        raise RuntimeError(
            "POS_DB=postgres requires the psycopg2-binary package: "
            ".venv/bin/pip install psycopg2-binary")
    raw = psycopg2.connect(
        host=os.environ.get("POS_DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("POS_DB_PORT", "5432")),
        user=os.environ.get("POS_DB_USER", "postgres"),
        password=os.environ.get("POS_DB_PASSWORD", ""),
        dbname=os.environ.get("POS_DB_NAME", "universapos"))
    raw.autocommit = False
    return _BackendConn(raw, "postgres")


from contextlib import contextmanager
from functools import wraps
import inspect


@contextmanager
def tx(conn):
    """All of the block or none of it, nesting safely.

    The outermost SQLite block takes the write lock at its start (BEGIN IMMEDIATE), so two tills selling at once
    wait for each other. A lock taken only at the first write fails at once with "database is locked" when
    another writer got in between the block's first read and that write.
    """
    outer = BACKEND == "sqlite" and not conn.in_transaction
    name = "app_tx_" + secrets.token_hex(8)
    conn.execute("BEGIN IMMEDIATE" if outer else f"SAVEPOINT {name}")
    try:
        yield
    except BaseException:
        if not outer:
            conn.execute(f"ROLLBACK TO {name}")
            conn.execute(f"RELEASE {name}")
        elif conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    if not outer:
        conn.execute(f"RELEASE {name}")
    elif conn.in_transaction:
        conn.execute("COMMIT")


def atomic(fn):
    """Run a function that takes ``conn`` as one transaction. Not for work that waits on the network."""
    signature = inspect.signature(fn)

    @wraps(fn)
    def run(*args, **kwargs):
        with tx(signature.bind(*args, **kwargs).arguments["conn"]):
            return fn(*args, **kwargs)
    return run




def get_db():
    """FastAPI dependency: one connection per request, committed on success."""
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Fixed core schema (protected). Never expose DDL for these to the app UI.
# --------------------------------------------------------------------------
CORE_DDL = [
    """CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY, value TEXT)""",
    """CREATE TABLE IF NOT EXISTS roles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE NOT NULL,
        is_system INTEGER DEFAULT 0,
        perms TEXT DEFAULT '{}')""",
    """CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL COLLATE NOCASE,
        password_hash TEXT NOT NULL,
        display_name TEXT NOT NULL DEFAULT '',
        role_id INTEGER NOT NULL REFERENCES roles(id),
        is_active INTEGER DEFAULT 1,
        business_id INTEGER DEFAULT 1,
        created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        created_at TEXT, expires_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, parent_id INTEGER REFERENCES categories(id),
        business_id INTEGER DEFAULT 1, is_archived INTEGER DEFAULT 0,
        created_at TEXT, updated_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS units (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, short TEXT DEFAULT '',
        business_id INTEGER DEFAULT 1, is_archived INTEGER DEFAULT 0,
        created_at TEXT, updated_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sku TEXT DEFAULT '', barcode TEXT DEFAULT '',
        name TEXT NOT NULL,
        category_id INTEGER REFERENCES categories(id),
        unit_id INTEGER REFERENCES units(id),
        cost_price REAL DEFAULT 0, sale_price REAL DEFAULT 0,
        tax_percent REAL DEFAULT 0,
        stock_qty REAL DEFAULT 0, min_stock REAL DEFAULT 0,
        is_archived INTEGER DEFAULT 0,
        created_at TEXT, updated_at TEXT)""",
    """CREATE INDEX IF NOT EXISTS ix_products_barcode ON products(barcode)""",
    """CREATE INDEX IF NOT EXISTS ix_products_name ON products(name)""",
    """CREATE TABLE IF NOT EXISTS customers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, phone TEXT DEFAULT '', email TEXT DEFAULT '',
        address TEXT DEFAULT '', tax_number TEXT DEFAULT '',
        balance REAL DEFAULT 0, is_archived INTEGER DEFAULT 0,
        created_at TEXT, updated_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS suppliers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, phone TEXT DEFAULT '', email TEXT DEFAULT '',
        address TEXT DEFAULT '', balance REAL DEFAULT 0,
        is_archived INTEGER DEFAULT 0,
        created_at TEXT, updated_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS sales (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        receipt_no TEXT UNIQUE,
        customer_id INTEGER REFERENCES customers(id),
        user_id INTEGER REFERENCES users(id),
        subtotal REAL DEFAULT 0, discount REAL DEFAULT 0,
        tax REAL DEFAULT 0, total REAL DEFAULT 0,
        paid REAL DEFAULT 0, change_due REAL DEFAULT 0,
        status TEXT DEFAULT 'completed',
        note TEXT DEFAULT '', created_at TEXT)""",
    """CREATE INDEX IF NOT EXISTS ix_sales_created ON sales(created_at)""",
    """CREATE TABLE IF NOT EXISTS sale_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
        product_id INTEGER REFERENCES products(id),
        name_snapshot TEXT DEFAULT '',
        qty REAL DEFAULT 1, unit_price REAL DEFAULT 0,
        discount REAL DEFAULT 0, tax REAL DEFAULT 0, total REAL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sale_id INTEGER REFERENCES sales(id) ON DELETE CASCADE,
        method TEXT DEFAULT 'cash', amount REAL DEFAULT 0,
        reference TEXT DEFAULT '', created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS purchases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        supplier_id INTEGER REFERENCES suppliers(id),
        ref TEXT DEFAULT '', total REAL DEFAULT 0,
        note TEXT DEFAULT '', user_id INTEGER,
        created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS purchase_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        purchase_id INTEGER NOT NULL REFERENCES purchases(id) ON DELETE CASCADE,
        product_id INTEGER REFERENCES products(id),
        qty REAL DEFAULT 0, cost_price REAL DEFAULT 0, total REAL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS stock_movements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL REFERENCES products(id),
        qty REAL NOT NULL, reason TEXT, ref_table TEXT DEFAULT '',
        ref_id INTEGER, user_id INTEGER, created_at TEXT)""",
    """CREATE INDEX IF NOT EXISTS ix_moves_product ON stock_movements(product_id)""",
    """CREATE TABLE IF NOT EXISTS expenses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        category TEXT DEFAULT '', amount REAL DEFAULT 0,
        paid_to TEXT DEFAULT '', note TEXT DEFAULT '',
        user_id INTEGER, created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS shifts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER, opened_at TEXT, closed_at TEXT,
        opening_float REAL DEFAULT 0, closing_cash REAL DEFAULT 0,
        status TEXT DEFAULT 'open')""",
    """CREATE TABLE IF NOT EXISTS audit_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER, action TEXT, entity TEXT, entity_id INTEGER,
        details TEXT DEFAULT '{}', created_at TEXT)""",
    """CREATE INDEX IF NOT EXISTS ix_audit_created ON audit_log(created_at)""",
    """CREATE TABLE IF NOT EXISTS backups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        filename TEXT NOT NULL, kind TEXT DEFAULT 'manual',
        note TEXT DEFAULT '', created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS counters (
        name TEXT PRIMARY KEY, value INTEGER DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY, applied_at TEXT)""",
    # ---- Business Builder metadata (the only place custom structure lives) --
    """CREATE TABLE IF NOT EXISTS bb_tables (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        tname TEXT UNIQUE NOT NULL,
        icon TEXT DEFAULT 'table', color TEXT DEFAULT '#2563eb',
        description TEXT DEFAULT '', display_field_id INTEGER,
        perms TEXT DEFAULT '{}',
        is_archived INTEGER DEFAULT 0,
        created_at TEXT, created_by INTEGER)""",
    """CREATE TABLE IF NOT EXISTS bb_fields (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        table_id INTEGER NOT NULL REFERENCES bb_tables(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        col_name TEXT NOT NULL,
        ftype TEXT NOT NULL,
        settings TEXT DEFAULT '{}',
        formula TEXT DEFAULT '',
        display_order INTEGER DEFAULT 0,
        is_archived INTEGER DEFAULT 0,
        created_at TEXT,
        UNIQUE(table_id, col_name))""",
    # ---- Extension custom fields on protected core tables -------------------
    """CREATE TABLE IF NOT EXISTS cfields (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        core_table TEXT NOT NULL,
        name TEXT NOT NULL,
        col_name TEXT NOT NULL,
        ftype TEXT NOT NULL,
        settings TEXT DEFAULT '{}',
        display_order INTEGER DEFAULT 0,
        is_archived INTEGER DEFAULT 0,
        created_at TEXT,
        UNIQUE(core_table, col_name))""",
]

MIGRATIONS = [
    (1, CORE_DDL),
]

# ---------------------------------------------------------------------------
# Migration 2: multi-business foundation. One shared database can host
# several businesses; every business-owned row carries business_id.
# Columns are added idempotently (the runner skips existing ones), so this
# migration is safe on both fresh and existing databases.
# ---------------------------------------------------------------------------
BIZ_DDL = [
    """CREATE TABLE IF NOT EXISTS businesses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE NOT NULL,
        is_active INTEGER DEFAULT 1,
        created_at TEXT)""",
    "ALTER TABLE users ADD COLUMN business_id INTEGER DEFAULT 1",
    "ALTER TABLE products ADD COLUMN business_id INTEGER DEFAULT 1",
    "ALTER TABLE customers ADD COLUMN business_id INTEGER DEFAULT 1",
    "ALTER TABLE suppliers ADD COLUMN business_id INTEGER DEFAULT 1",
    "ALTER TABLE sales ADD COLUMN business_id INTEGER DEFAULT 1",
    "ALTER TABLE purchases ADD COLUMN business_id INTEGER DEFAULT 1",
    "ALTER TABLE expenses ADD COLUMN business_id INTEGER DEFAULT 1",
    "ALTER TABLE bb_tables ADD COLUMN business_id INTEGER DEFAULT 1",
    "ALTER TABLE bb_tables ADD COLUMN archived_at TEXT",
    "CREATE INDEX IF NOT EXISTS ix_bbtables_biz ON bb_tables(business_id)",
]

MIGRATIONS.append((2, BIZ_DDL))


# ---------------------------------------------------------------------------
# Migration 4: sale returns + external POS connections (read-only agent data)
# ---------------------------------------------------------------------------
EXT_DDL = [
    "ALTER TABLE sales ADD COLUMN returned_for INTEGER",
    "ALTER TABLE expenses ADD COLUMN reverses_id INTEGER",
    """CREATE TABLE IF NOT EXISTS ext_connections (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        backend TEXT NOT NULL DEFAULT 'sqlite',
        config TEXT DEFAULT '{}',
        status TEXT DEFAULT 'new',
        last_error TEXT DEFAULT '',
        last_sync TEXT,
        created_at TEXT, created_by INTEGER)""",
    """CREATE TABLE IF NOT EXISTS ext_tables (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        connection_id INTEGER NOT NULL,
        table_name TEXT NOT NULL,
        row_count INTEGER DEFAULT 0,
        approved INTEGER DEFAULT 0,
        schema_json TEXT DEFAULT '[]',
        UNIQUE(connection_id, table_name))""",
]

MIGRATIONS.append((4, EXT_DDL))


# ---------------------------------------------------------------------------
# Migration 5: public form configuration per builder list
# ---------------------------------------------------------------------------
PUBLIC_FORM_DDL = [
    "ALTER TABLE bb_tables ADD COLUMN public_form TEXT DEFAULT '{}'",
]

MIGRATIONS.append((5, PUBLIC_FORM_DDL))


# ---------------------------------------------------------------------------
# Migration 6: categories/units join the standard entity model — every other
# entity router (products, customers, suppliers) assumes is_archived for the
# recycle bin and business_id for tenant isolation, but these two tables were
# created without them, which crashed their endpoints with 500s. Existing
# rows become part of business 1 (the default), matching the old global
# behaviour for single-business installs.
# ---------------------------------------------------------------------------
CAT_UNIT_DDL = [
    "ALTER TABLE categories ADD COLUMN business_id INTEGER DEFAULT 1",
    "ALTER TABLE categories ADD COLUMN is_archived INTEGER DEFAULT 0",
    "ALTER TABLE units ADD COLUMN business_id INTEGER DEFAULT 1",
    "ALTER TABLE units ADD COLUMN is_archived INTEGER DEFAULT 0",
]

MIGRATIONS.append((6, CAT_UNIT_DDL))


# ---------------------------------------------------------------------------
# Migration 7: per-tenant usernames. Legacy schemas had a global UNIQUE on
# users.username, which stopped two shops from both having an employee named
# 'ali'. Uniqueness becomes (business_id, username) — enforced by this index
# on fresh databases; the procedural rebuild for existing databases lives in
# _ensure_tenant_usernames() (called from init_db, sqlite-only).
# ---------------------------------------------------------------------------
TENANT_DDL = [
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_biz_username "
    "ON users(business_id, username)",
]

MIGRATIONS.append((7, TENANT_DDL))


# ---------------------------------------------------------------------------
# Migration 8: production integrity and ownership metadata. All additions are
# nullable/defaulted or new tables so existing installations can be upgraded
# without discarding their operational history.
# ---------------------------------------------------------------------------
PRODUCTION_DDL = [
    """CREATE TABLE IF NOT EXISTS tenant_settings (
        business_id INTEGER NOT NULL,
        key TEXT NOT NULL,
        value TEXT,
        PRIMARY KEY(business_id, key))""",
    "ALTER TABLE audit_log ADD COLUMN business_id INTEGER DEFAULT 1",
    "CREATE INDEX IF NOT EXISTS ix_audit_biz ON audit_log(business_id, id)",
    "ALTER TABLE ext_connections ADD COLUMN business_id INTEGER DEFAULT 1",
    "CREATE INDEX IF NOT EXISTS ix_ext_connections_biz ON ext_connections(business_id)",
    "ALTER TABLE cfields ADD COLUMN business_id INTEGER DEFAULT 1",
    "CREATE INDEX IF NOT EXISTS ix_cfields_biz ON cfields(business_id, core_table)",
    "ALTER TABLE sale_items ADD COLUMN unit_cost REAL",
    "ALTER TABLE sale_items ADD COLUMN order_discount REAL DEFAULT 0",
    "ALTER TABLE sale_items ADD COLUMN returned_qty REAL DEFAULT 0",
    "ALTER TABLE backups ADD COLUMN size_bytes INTEGER DEFAULT 0",
    "ALTER TABLE shifts ADD COLUMN business_id INTEGER DEFAULT 1",
    "ALTER TABLE shifts ADD COLUMN expected_cash REAL DEFAULT 0",
    "ALTER TABLE shifts ADD COLUMN variance REAL DEFAULT 0",
    "ALTER TABLE shifts ADD COLUMN note TEXT DEFAULT ''",
    "ALTER TABLE users ADD COLUMN must_change_password INTEGER DEFAULT 0",
    """CREATE TABLE IF NOT EXISTS app_idempotency (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        business_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        operation VARCHAR(64) NOT NULL,
        idem_key VARCHAR(255) NOT NULL,
        request_hash VARCHAR(64) NOT NULL,
        response_json TEXT,
        created_at TEXT,
        UNIQUE(business_id, user_id, operation, idem_key))""",
    """CREATE TABLE IF NOT EXISTS app_return_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        return_sale_item_id INTEGER NOT NULL UNIQUE,
        original_sale_item_id INTEGER NOT NULL,
        qty REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS uploads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        business_id INTEGER NOT NULL,
        user_id INTEGER,
        filename TEXT UNIQUE NOT NULL,
        original_name TEXT DEFAULT '',
        content_type TEXT DEFAULT '',
        size_bytes INTEGER DEFAULT 0,
        created_at TEXT)""",
    "CREATE INDEX IF NOT EXISTS ix_uploads_biz ON uploads(business_id, filename)",
    """CREATE TABLE IF NOT EXISTS customer_ledger (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        business_id INTEGER NOT NULL,
        customer_id INTEGER NOT NULL REFERENCES customers(id),
        sale_id INTEGER REFERENCES sales(id),
        entry_type TEXT NOT NULL,
        amount REAL NOT NULL,
        note TEXT DEFAULT '',
        user_id INTEGER,
        created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS ix_customer_ledger ON customer_ledger(business_id, customer_id, id)",
    """CREATE TABLE IF NOT EXISTS supplier_ledger (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        business_id INTEGER NOT NULL,
        supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
        purchase_id INTEGER REFERENCES purchases(id),
        entry_type TEXT NOT NULL,
        amount REAL NOT NULL,
        note TEXT DEFAULT '',
        user_id INTEGER,
        created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS ix_supplier_ledger ON supplier_ledger(business_id, supplier_id, id)",
]

MIGRATIONS.append((8, PRODUCTION_DDL))


# ---------------------------------------------------------------------------
# Migration 9: AI Agent accounts. The standalone pos-agent product signs up /
# signs in here (AI-only customers, NOT POS tenants) and the Platform Console
# supervises them: which database the agent is pointed at, whether the account
# is active, and how much platform AI it has consumed. No shop data, no users,
# no business_id — an agent is its own isolated record.
# ---------------------------------------------------------------------------
AGENT_DDL = [
    """CREATE TABLE IF NOT EXISTS agents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        email TEXT DEFAULT '',
        db_kind TEXT DEFAULT '',
        db_target TEXT DEFAULT '',
        is_active INTEGER DEFAULT 1,
        token_hash TEXT DEFAULT '',
        questions INTEGER DEFAULT 0,
        tokens INTEGER DEFAULT 0,
        cost_usd REAL DEFAULT 0,
        created_at TEXT,
        last_seen TEXT)""",
]

MIGRATIONS.append((9, AGENT_DDL))

# Migration 10: held sales, supplier money, purchase orders and returns, income, cash drawer.
# Additive only: dropping these tables and columns returns the older schema.
TRADE_DDL = [
    "CREATE TABLE IF NOT EXISTS held_sales (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "user_id INTEGER, label TEXT DEFAULT '', cart TEXT NOT NULL, created_at TEXT)",
    "CREATE TABLE IF NOT EXISTS purchase_orders (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "supplier_id INTEGER NOT NULL, status TEXT NOT NULL, note TEXT DEFAULT '', user_id INTEGER, created_at TEXT, updated_at TEXT)",
    "CREATE TABLE IF NOT EXISTS purchase_order_items (id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL, "
    "product_id INTEGER NOT NULL, qty REAL NOT NULL, cost_price REAL DEFAULT 0, received REAL DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS purchase_returns (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "purchase_id INTEGER NOT NULL, purchase_item_id INTEGER NOT NULL, qty REAL NOT NULL, total REAL NOT NULL, "
    "user_id INTEGER, created_at TEXT)",
    "CREATE TABLE IF NOT EXISTS other_income (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "source TEXT DEFAULT '', amount REAL NOT NULL, method TEXT DEFAULT 'cash', note TEXT DEFAULT '', user_id INTEGER, "
    "created_at TEXT, reverses_id INTEGER)",
    "CREATE TABLE IF NOT EXISTS cash_moves (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "user_id INTEGER, kind TEXT NOT NULL, amount REAL NOT NULL, method TEXT DEFAULT 'cash', ref_id INTEGER, "
    "note TEXT DEFAULT '', created_at TEXT)",
    "ALTER TABLE payments ADD COLUMN user_id INTEGER",
    "ALTER TABLE payments ADD COLUMN business_id INTEGER",
    "ALTER TABLE expenses ADD COLUMN method TEXT DEFAULT 'cash'",
    "ALTER TABLE supplier_ledger ADD COLUMN method TEXT",
    "ALTER TABLE purchases ADD COLUMN paid REAL",
    "ALTER TABLE shifts ADD COLUMN business_id INTEGER DEFAULT 1",
    "ALTER TABLE shifts ADD COLUMN expected REAL",
    "ALTER TABLE shifts ADD COLUMN summary TEXT",
    "ALTER TABLE customers ADD COLUMN credit_limit REAL DEFAULT 0",
]

MIGRATIONS.append((10, TRADE_DDL))

# Forecast snapshots, kept so a forecast can later be compared with what sold. Additive.
MIGRATIONS.append((11, [
    "CREATE TABLE IF NOT EXISTS analytics_forecasts (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "product_id INTEGER NOT NULL, from_date TEXT NOT NULL, version TEXT, made_at TEXT, result TEXT NOT NULL, "
    "UNIQUE(business_id, product_id, from_date))",
]))

# Photographed paper ledgers and WhatsApp messages. Additive.
MIGRATIONS.append((12, [
    "CREATE TABLE IF NOT EXISTS ledger_pages (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "sha256 TEXT NOT NULL, filename TEXT, path TEXT NOT NULL, engine TEXT, message TEXT, rows TEXT NOT NULL, user_id INTEGER, "
    "created_at TEXT, UNIQUE(business_id, sha256))",
    "CREATE TABLE IF NOT EXISTS ledger_imports (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "entry_key TEXT NOT NULL, page_id INTEGER, row_no INTEGER, user_id INTEGER, created_at TEXT)",
    "CREATE TABLE IF NOT EXISTS wa_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "dedupe TEXT NOT NULL, kind TEXT NOT NULL, ref_id INTEGER, recipient TEXT, to_number TEXT, template TEXT, params TEXT, "
    "status TEXT NOT NULL, error TEXT, provider_id TEXT, attempts INTEGER DEFAULT 0, user_id INTEGER, created_at TEXT, "
    "sent_at TEXT, UNIQUE(business_id, dedupe))",
]))


def _apply_statement(conn, stmt):
    """Run a migration statement; skip ALTER TABLE ADD COLUMN when the
    column already exists (idempotent re-runs / partial upgrades)."""
    m = re.match(r"\s*ALTER\s+TABLE\s+(\w+)\s+ADD\s+COLUMN\s+(\w+)",
                 stmt, re.I)
    if m and column_exists(conn, m.group(1), m.group(2)):
        return
    conn.execute(stmt)


# --------------------------------------------------------------------------
# Settings / counters helpers
# --------------------------------------------------------------------------
def get_setting(conn, key, default=None, business_id=None):
    if business_id is not None:
        if table_exists(conn, "tenant_settings"):
            row = conn.execute(
                "SELECT value FROM tenant_settings WHERE business_id=? AND key=?",
                (business_id, key)).fetchone()
            if row:
                return row["value"]
        # Read databases produced before tenant_settings existed.
        legacy = conn.execute(
            "SELECT value FROM settings WHERE key=?",
            (f"tenant:{business_id}:{key}",)).fetchone()
        if legacy:
            return legacy["value"]
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn, key, value, business_id=None):
    if business_id is not None:
        if not table_exists(conn, "tenant_settings"):
            return set_setting(conn, f"tenant:{business_id}:{key}", value)
        if BACKEND == "mysql":
            conn.execute(
                "INSERT INTO tenant_settings(business_id,key,value) VALUES(?,?,?) "
                "ON DUPLICATE KEY UPDATE value=VALUES(value)",
                (business_id, key, str(value)))
        else:
            conflict = ("ON CONFLICT(business_id,key) DO UPDATE SET "
                        "value=excluded.value")
            if BACKEND == "postgres":
                conflict = ("ON CONFLICT(business_id,key) DO UPDATE SET "
                            "value=EXCLUDED.value")
            conn.execute(
                "INSERT INTO tenant_settings(business_id,key,value) VALUES(?,?,?) "
                + conflict, (business_id, key, str(value)))
        return
    if BACKEND == "mysql":
        conn.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON DUPLICATE KEY UPDATE value=VALUES(value)", (key, str(value)))
    elif BACKEND == "postgres":
        conn.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value",
            (key, str(value)))
    else:
        conn.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)))


def next_counter(conn, name, start=1):
    """Atomic named counter (receipt numbers, auto-number fields)."""
    if BACKEND == "mysql":
        conn.execute(
            "INSERT INTO counters(name,value) VALUES(?,?) "
            "ON DUPLICATE KEY UPDATE value=value+1", (name, start))
    elif BACKEND == "postgres":
        conn.execute(
            "INSERT INTO counters(name,value) VALUES(?,?) "
            "ON CONFLICT(name) DO UPDATE SET value=counters.value+1",
            (name, start))
    else:
        conn.execute(
            "INSERT INTO counters(name,value) VALUES(?,?) "
            "ON CONFLICT(name) DO UPDATE SET value=value+1", (name, start))
    row = conn.execute("SELECT value FROM counters WHERE name=?", (name,)).fetchone()
    return row["value"]


def table_exists(conn, name):
    if BACKEND == "sqlite":
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()
        return row is not None
    schema = ("table_schema=DATABASE()" if BACKEND == "mysql"
              else "table_schema=current_schema()")
    row = conn.execute(
        f"SELECT COUNT(*) c FROM information_schema.tables "
        f"WHERE {schema} AND table_name=?", (name,)).fetchone()
    return row["c"] > 0


def column_exists(conn, table, column):
    if BACKEND == "sqlite":
        rows = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
        return any(r["name"] == column for r in rows)
    schema = ("table_schema=DATABASE()" if BACKEND == "mysql"
              else "table_schema=current_schema()")
    row = conn.execute(
        f"SELECT COUNT(*) c FROM information_schema.columns "
        f"WHERE {schema} AND table_name=? AND column_name=?",
        (table, column)).fetchone()
    return row["c"] > 0


def _post_migration_integrity(conn):
    """Backfill ownership and deduplicate seed data before enforcing indexes."""
    conn.execute(
        "UPDATE audit_log SET business_id=COALESCE((SELECT u.business_id "
        "FROM users u WHERE u.id=audit_log.user_id),1) "
        "WHERE business_id IS NULL")
    if table_exists(conn, "ext_connections"):
        conn.execute(
            "UPDATE ext_connections SET business_id=COALESCE((SELECT u.business_id "
            "FROM users u WHERE u.id=ext_connections.created_by),1) "
            "WHERE business_id IS NULL")

    # Older Builder physical tables had no row tenant key. Their metadata is
    # authoritative: all existing rows are assigned to that list's owner.
    for table in conn.execute(
            "SELECT tname, business_id FROM bb_tables WHERE tname LIKE 'cx_%'"
    ).fetchall():
        tname = table["tname"]
        if not re.fullmatch(r"cx_[a-z0-9_]+", tname or ""):
            continue
        if table_exists(conn, tname) and not column_exists(conn, tname, "business_id"):
            conn.execute(f'ALTER TABLE "{tname}" ADD COLUMN business_id INTEGER')
        if column_exists(conn, tname, "business_id"):
            conn.execute(
                f'UPDATE "{tname}" SET business_id=? WHERE business_id IS NULL',
                (table["business_id"] or 1,))
            conn.execute(
                f'CREATE INDEX IF NOT EXISTS "ix_{tname}_biz" '
                f'ON "{tname}"(business_id)')

    # Merge duplicate default units without breaking existing product links.
    conn.execute(
        "UPDATE products SET unit_id=(SELECT MIN(keep.id) FROM units keep "
        "JOIN units old ON old.id=products.unit_id "
        "WHERE keep.business_id=old.business_id "
        "AND keep.name=old.name COLLATE NOCASE AND keep.short=old.short) "
        "WHERE unit_id IS NOT NULL")
    conn.execute(
        "DELETE FROM units WHERE id NOT IN (SELECT MIN(id) FROM units "
        "GROUP BY business_id, name COLLATE NOCASE, short)")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ix_units_biz_name_short "
        "ON units(business_id, name COLLATE NOCASE, short)")


# --------------------------------------------------------------------------
# Init / migrations / first-run defaults
# --------------------------------------------------------------------------
DEFAULT_SETTINGS = {
    "shop_name": "My Shop",
    "currency": "Rs.",
    "currency_position": "before",  # before | after
    "date_format": "%d-%m-%Y",
    "default_tax_percent": "0",
    "receipt_footer": "Thank you for your business!",
    "language": "en",              # en | ur
    "low_stock_alert": "1",
    "ai_enabled": "0",
    "archive_retention_days": "30",  # archived tables purged after N days
    "timezone": os.environ.get("POS_TIMEZONE", "UTC"),
}

DEFAULT_ROLES = [
    ("business_owner", 1, '{"builder":true,"backups":true,"users":true}'),
    ("owner", 1, '{"builder":true,"backups":true,"users":true}'),
    ("manager", 1, '{"builder":false,"backups":false,"users":false}'),
    ("cashier", 1, '{"builder":false,"backups":false,"users":false}'),
    ("superadmin", 1, '{"builder":true,"backups":true,"users":true}'),
]


def _ensure_tenant_usernames(conn):
    """Rebuild the users table for per-business username uniqueness (sqlite).

    Legacy databases carry `username TEXT UNIQUE` from migration 1, which
    prevents two shops from both having an employee named 'ali'. This rebuilds
    the table so uniqueness is enforced by ix_users_biz_username on
    (business_id, username) instead. Idempotent: skipped once the table no
    longer declares the global UNIQUE.

    Runs on a dedicated connection with foreign_keys=OFF: user ids are
    preserved, so existing references (sessions, audit_log) stay valid, but
    live sessions are signed out once by the table swap.
    """
    if BACKEND != "sqlite":
        return
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='users'"
    ).fetchone()
    if not row or "UNIQUE" not in (row["sql"] or "").upper():
        return  # already rebuilt (or fresh schema)

    import sqlite3
    raw = sqlite3.connect(str(DB_PATH), timeout=30, isolation_level=None)
    try:
        raw.execute("PRAGMA foreign_keys=OFF")
        raw.execute("BEGIN")
        raw.execute("""CREATE TABLE users_tenant (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            display_name TEXT NOT NULL DEFAULT '',
            role_id INTEGER NOT NULL REFERENCES roles(id),
            is_active INTEGER DEFAULT 1,
            business_id INTEGER DEFAULT 1,
            created_at TEXT)""")
        raw.execute("""INSERT INTO users_tenant(id, username, password_hash,
                        display_name, role_id, is_active, business_id, created_at)
                        SELECT id, username, password_hash, display_name, role_id,
                               is_active, COALESCE(business_id, 1), created_at
                        FROM users""")
        raw.execute("DROP TABLE users")
        raw.execute("ALTER TABLE users_tenant RENAME TO users")
        raw.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_biz_username "
                    "ON users(business_id, username)")
        raw.execute("COMMIT")
    except Exception:
        raw.execute("ROLLBACK")
        raise
    finally:
        raw.close()


# What the assistant remembers (see agent_memory.py). Additive.
MIGRATIONS.append((13, [
    "CREATE TABLE IF NOT EXISTS agent_memory (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "user_id INTEGER NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, at REAL NOT NULL)",
    "CREATE INDEX IF NOT EXISTS ix_agent_memory ON agent_memory(business_id, kind, key)",
    "CREATE INDEX IF NOT EXISTS ix_agent_memory_user ON agent_memory(business_id, user_id, kind, id)",
]))


# Product description and a customer's standing discount. Additive.
MIGRATIONS.append((14, [
    "ALTER TABLE products ADD COLUMN description TEXT",
    "ALTER TABLE customers ADD COLUMN discount_percent REAL DEFAULT 0",
]))


# One permanent chat per person: live messages, compressed logs of older chats, and the rolling summary. Additive.
MIGRATIONS.append((15, [
    "CREATE TABLE IF NOT EXISTS chats (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "user_id INTEGER NOT NULL, started_at REAL NOT NULL)",
    "CREATE TABLE IF NOT EXISTS chat_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "user_id INTEGER NOT NULL, chat_id INTEGER NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, tool TEXT DEFAULT '', at REAL NOT NULL)",
    "CREATE INDEX IF NOT EXISTS ix_chat_messages_user ON chat_messages(business_id, user_id, id)",
    "CREATE TABLE IF NOT EXISTS chat_archive (id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER NOT NULL, "
    "user_id INTEGER NOT NULL, chat_id INTEGER NOT NULL, first_id INTEGER NOT NULL, last_id INTEGER NOT NULL, "
    "messages INTEGER NOT NULL, started_at REAL, ended_at REAL, log BLOB NOT NULL)",
    "CREATE INDEX IF NOT EXISTS ix_chat_archive_user ON chat_archive(business_id, user_id, id)",
    "CREATE TABLE IF NOT EXISTS chat_memory (business_id INTEGER NOT NULL, user_id INTEGER NOT NULL, upto INTEGER NOT NULL DEFAULT 0, "
    "summary TEXT NOT NULL DEFAULT '', PRIMARY KEY (business_id, user_id))",
]))


def init_db():
    conn = connect()
    try:
        applied = {
            r["version"]
            for r in conn.execute("SELECT version FROM schema_migrations").fetchall()
        } if table_exists(conn, "schema_migrations") else set()
        for version, statements in MIGRATIONS:
            # Idempotent statements ALWAYS run (self-healing): the version log
            # only tells us what was recorded, never what actually exists. A
            # database whose log says "applied" but whose tables/columns were
            # later dropped is repaired here instead of crashing on startup.
            conn.execute("SAVEPOINT app_tx")
            try:
                for stmt in statements:
                    _apply_statement(conn, stmt)
                if version not in applied:
                    conn.execute(
                        "INSERT INTO schema_migrations(version, applied_at) VALUES(?,?)",
                        (version, shop_now()),
                    )
                conn.execute("RELEASE app_tx")
            except Exception:
                conn.execute("ROLLBACK TO app_tx")
                raise
        conn.execute("SAVEPOINT app_tx")
        try:
            _post_migration_integrity(conn)
            _ensure_tenant_usernames(conn)
            conn.execute("RELEASE app_tx")
        except Exception:
            conn.execute("ROLLBACK TO app_tx")
            raise
        if BACKEND == "sqlite" and os.environ.get("POS_LOCAL"):
            conn.commit()
            localtime.convert(DB_PATH, backup_dir=BACKUP_DIR)
        _seed_defaults(conn)
        conn.commit()
    finally:
        conn.close()


def _seed_defaults(conn):
    import json as _json
    from .security import hash_password

    for name, is_system, perms in DEFAULT_ROLES:
        conn.execute(
            "INSERT OR IGNORE INTO roles(name, is_system, perms) VALUES(?,?,?)",
            (name, is_system, perms),
        )
    # Every business has one Business Owner: its earliest active owner. To undo, set those users back to "owner".
    conn.execute(
        "UPDATE users SET role_id=(SELECT id FROM roles WHERE name='business_owner') WHERE id IN ("
        "SELECT MIN(u.id) FROM users u JOIN roles r ON r.id=u.role_id WHERE r.name='owner' AND u.is_active=1 "
        "AND u.business_id NOT IN (SELECT u2.business_id FROM users u2 JOIN roles r2 ON r2.id=u2.role_id "
        "WHERE r2.name='business_owner') GROUP BY u.business_id)")
    # default business (id 1) — every existing row already defaults to it
    if not conn.execute("SELECT 1 FROM businesses LIMIT 1").fetchone():
        conn.execute(
            "INSERT INTO businesses(name, created_at) VALUES(?,?)",
            ("My Business", shop_now()),
        )
    # A shop computer gets no platform account: nobody on the platform may see shop data.
    if not os.environ.get("POS_LOCAL") and not conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        import logging
        import secrets
        sa = conn.execute("SELECT id FROM roles WHERE name='superadmin'").fetchone()
        configured = os.environ.get("POS_INITIAL_ADMIN_PASSWORD")
        initial_password = configured or secrets.token_urlsafe(14)
        if len(initial_password) < 8:
            raise RuntimeError("POS_INITIAL_ADMIN_PASSWORD must be at least 8 characters")
        conn.execute(
            "INSERT INTO users(username, password_hash, display_name, role_id, "
            "is_active, business_id, created_at, must_change_password) "
            "VALUES(?,?,?,?,1,1,?,1)",
            ("admin", hash_password(initial_password), "Platform Administrator",
             sa["id"], shop_now()),
        )
        if not configured:
            logging.getLogger("universapos").warning(
                "First-run administrator: admin / %s (change this password now)",
                initial_password)
    # Never promote accounts by username: tenant owners may legitimately be
    # called 'admin'. Platform privileges are assigned only during provisioning.
    for k, v in DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
    # UniversaPOS is cloud/multi-tenant only. Retire the old single-shop
    # "local mode" flag so nothing can fall back to it.
    conn.execute("DELETE FROM settings WHERE key='deployment_mode'")
    for business in conn.execute("SELECT id FROM businesses").fetchall():
        for name, short in (("Piece", "pc"), ("Kilogram", "kg"), ("Litre", "ltr")):
            conn.execute(
                "INSERT OR IGNORE INTO units(name, short, business_id, created_at, "
                "updated_at) VALUES(?,?,?,?,?)",
                (name, short, business["id"], shop_now(), shop_now()))
