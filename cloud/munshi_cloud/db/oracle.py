"""Oracle Autonomous Database backend (python-oracledb, thin mode, wallet mTLS).

Two independent databases, each with its own pool, opened by munshi_cloud.db.open_database(target=...):

  core   accounts, sessions, licences, devices, entitlements, plans, audit_log   (the request path depends on it)
  logs   AI usage, observability, query_log, errors, performance                 (best effort; never blocks a request)

Thin mode needs no Oracle Instant Client: the wallet folder alone carries tnsnames.ora, the certificates and the key, and the
DSN is the service alias inside it (for example `munshicore_tp`). Nothing here reads or writes the wallet; it is handed to the
driver by path, and the password comes from the environment, never from a file in the repository or from the command line.

The application user is never ADMIN and holds no DDL rights: the schema is owned by a separate, no-authentication schema owner
and created by `python -m munshi_cloud db-setup`. So `extend()` records table metadata and runs nothing, and `migrate()` is a
no-op; the versioned files in munshi_cloud/sql/ are the only source of DDL.
"""

from __future__ import annotations

import logging
import os
import threading
from contextlib import contextmanager
from pathlib import Path

from .oracle_sql import translate_script, translate_statement

log = logging.getLogger("munshi.db.oracle")

POOL_DEFAULTS = {"core": (1, 4), "logs": (1, 2)}      # (min, max) sessions: the production VM has about 1 GB of memory


class OracleConfigError(RuntimeError):
    """The Oracle settings are missing or unusable. Raised before any connection is attempted."""


def _env(name: str, env) -> str:
    return (env.get(name) or "").strip()


def oracle_settings(target: str, env=None) -> dict:
    """Read one database's settings. Values are never logged; only names appear in messages."""
    env = os.environ if env is None else env
    prefix = f"MUNSHI_ORACLE_{target.upper()}_"
    missing = [prefix + key for key in ("USER", "PASSWORD", "DSN", "WALLET_DIR") if not _env(prefix + key, env)]
    if missing:
        raise OracleConfigError(f"Oracle {target} is not configured: set {', '.join(missing)}.")
    wallet = Path(_env(prefix + "WALLET_DIR", env))
    minimum, maximum = POOL_DEFAULTS.get(target, (1, 2))
    return {
        "schema": (_env(prefix + "SCHEMA", env) or f"MUNSHI_{target.upper()}").upper(),
        "user": _env(prefix + "USER", env),
        "password": _env(prefix + "PASSWORD", env),
        "dsn": _env(prefix + "DSN", env),
        "wallet_dir": wallet,
        "wallet_password": _env(prefix + "WALLET_PASSWORD", env) or None,
        "pool_min": int(_env(prefix + "POOL_MIN", env) or minimum),
        "pool_max": int(_env(prefix + "POOL_MAX", env) or maximum),
    }


def check_wallet(directory: Path) -> list[str]:
    """Names of the wallet files that are missing. The contents are never opened."""
    needed = ("tnsnames.ora", "ewallet.pem")      # thin mode reads the PEM wallet and the alias list; sqlnet.ora is optional
    if not directory.is_dir():
        return [f"{directory} (folder does not exist)"]
    return [name for name in needed if not (directory / name).is_file()]


def check_not_admin(user: str) -> None:
    if user.strip().upper() in {"ADMIN", "SYS", "SYSTEM"}:
        raise OracleConfigError("The application must not connect as ADMIN, SYS or SYSTEM. Use the application user created by db-setup.")


def _clean(params):
    """Booleans become 0/1 (Oracle has no boolean column type here) and sequences become the tuple oracledb expects."""
    if params is None:
        return []
    if isinstance(params, dict):
        return {key: int(value) if isinstance(value, bool) else value for key, value in params.items()}
    return [int(value) if isinstance(value, bool) else value for value in params]


def _output_type_handler(cursor, metadata):
    """NUMBER with no scale comes back as int, everything else as float; CLOBs come back as str."""
    import oracledb

    if metadata.type_code is oracledb.DB_TYPE_NUMBER:
        if metadata.scale in (0, None) and (metadata.precision or 0) <= 18:
            return cursor.var(int, arraysize=cursor.arraysize)
        return cursor.var(float, arraysize=cursor.arraysize)
    if metadata.type_code in (oracledb.DB_TYPE_CLOB, oracledb.DB_TYPE_NCLOB):
        return cursor.var(oracledb.DB_TYPE_LONG, arraysize=cursor.arraysize)
    if metadata.type_code is oracledb.DB_TYPE_BLOB:
        return cursor.var(oracledb.DB_TYPE_LONG_RAW, arraysize=cursor.arraysize)
    return None


class _Cursor:
    """What `with db.tx() as c` yields: the application's own SQL in, Oracle out."""

    def __init__(self, db: "OracleDatabase", cursor):
        self._db, self._cursor = db, cursor
        self.rowcount = 0

    def execute(self, sql: str, params=()):
        self._cursor.execute(self._db.translate(sql), _clean(params))
        self.rowcount = self._cursor.rowcount
        return self

    def fetchone(self):
        row = self._cursor.fetchone()
        return self._db._as_dict(self._cursor, row) if row else None

    def fetchall(self):
        return [self._db._as_dict(self._cursor, row) for row in self._cursor.fetchall()]


class OracleDatabase:
    dialect = "oracle"

    def __init__(self, target: str = "core", env=None, settings: dict | None = None, pool=None):
        self.target = target
        self._settings = settings or oracle_settings(target, env)
        check_not_admin(self._settings["user"])
        self._table_cache: dict[str, tuple[list[str], list[str]]] = {}
        self._lock = threading.Lock()
        self._pool = pool if pool is not None else self._create_pool()

    # ---------------------------------------------------------------- connection
    def _create_pool(self):
        try:
            import oracledb
        except ImportError as exc:  # pragma: no cover - depends on the deployment image
            raise OracleConfigError("MUNSHI_DB_ENGINE=oracle needs the oracledb package (pip install 'munshi-cloud[oracle]').") from exc
        settings = self._settings
        missing = check_wallet(settings["wallet_dir"])
        if missing:
            raise OracleConfigError(f"The {self.target} wallet is incomplete: missing {', '.join(missing)}.")
        oracledb.defaults.fetch_lobs = False
        log.info("opening the %s database pool (dsn alias %s, %d-%d sessions)", self.target, settings["dsn"], settings["pool_min"], settings["pool_max"])
        return oracledb.create_pool(
            user=settings["user"], password=settings["password"], dsn=settings["dsn"],
            config_dir=str(settings["wallet_dir"]), wallet_location=str(settings["wallet_dir"]), wallet_password=settings["wallet_password"],
            min=settings["pool_min"], max=settings["pool_max"], increment=1,
            ping_interval=60, timeout=300, wait_timeout=10_000, retry_count=1, retry_delay=2,
            session_callback=self._on_new_session,
        )

    @contextmanager
    def _connection(self):
        """Every session resolves unqualified names in the schema owner's schema, so the application's SQL needs no
        prefix. The application user owns nothing itself: see db/oracle_setup.py for how the two users differ."""
        connection = self._pool.acquire()
        try:
            connection.outputtypehandler = _output_type_handler
            yield connection
        finally:
            self._pool.release(connection)

    def _on_new_session(self, connection, requested_tag) -> None:
        """Called by the pool once per new session, not once per request. Points name resolution at the schema owner."""
        cursor = connection.cursor()
        try:
            cursor.execute(f"ALTER SESSION SET CURRENT_SCHEMA = {self._settings['schema']}")
        finally:
            cursor.close()

    # ---------------------------------------------------------------- translation
    def translate(self, sql: str) -> str:
        return translate_statement(sql, self._table_info)

    def _table_info(self, table: str):
        """Columns and primary key from Oracle's own catalogue, cached. Used to turn INSERT OR REPLACE into a MERGE."""
        with self._lock:
            cached = self._table_cache.get(table)
        if cached:
            return cached
        schema = self._settings["schema"]
        with self._connection() as connection:
            cursor = connection.cursor()
            # all_* and not user_*: the tables belong to the schema owner, not to the application user connected here.
            cursor.execute(
                "SELECT column_name FROM all_tab_columns WHERE owner = :1 AND table_name = UPPER(:2) ORDER BY column_id",
                [schema, table])
            columns = [row[0].lower() for row in cursor.fetchall()]
            cursor.execute(
                "SELECT c.column_name FROM all_cons_columns c JOIN all_constraints k ON k.owner = c.owner AND k.constraint_name = c.constraint_name "
                "WHERE k.constraint_type = 'P' AND c.owner = :1 AND c.table_name = UPPER(:2) ORDER BY c.position",
                [schema, table])
            keys = [row[0].lower() for row in cursor.fetchall()]
        info = (columns, keys)
        with self._lock:
            self._table_cache[table] = info
        return info

    def columns(self, table: str) -> list[str]:
        """The column names of a table, from Oracle's own catalogue. Used to check a schema, never to change one."""
        return list(self._table_info(table)[0])

    @staticmethod
    def _as_dict(cursor, row) -> dict:
        return {description[0].lower(): value for description, value in zip(cursor.description, row)}

    # ---------------------------------------------------------------- the engine interface
    def extend(self, schema: str) -> None:
        """No DDL: the application user cannot create tables. The script is parsed only so INSERT OR REPLACE knows the columns."""
        for statement in translate_script(schema):
            match = statement.upper().split()
            if len(match) > 2 and match[0] == "CREATE" and match[1] == "TABLE":
                log.debug("%s schema: %s is expected to exist already", self.target, match[2].split("(")[0])

    def migrate(self, migrations) -> list[int]:
        """Schema changes ship as files in munshi_cloud/sql/ and are applied by db-setup, never by a running server."""
        return []

    @contextmanager
    def tx(self):
        with self._connection() as connection:
            cursor = connection.cursor()
            try:
                yield _Cursor(self, cursor)
                connection.commit()
            except BaseException:
                connection.rollback()
                raise
            finally:
                cursor.close()

    def one(self, sql: str, params=()) -> dict | None:
        with self._connection() as connection:
            cursor = connection.cursor()
            try:
                cursor.execute(self.translate(sql), _clean(params))
                row = cursor.fetchone()
                return self._as_dict(cursor, row) if row else None
            finally:
                cursor.close()

    def all(self, sql: str, params=()) -> list[dict]:
        with self._connection() as connection:
            cursor = connection.cursor()
            try:
                cursor.execute(self.translate(sql), _clean(params))
                return [self._as_dict(cursor, row) for row in cursor.fetchall()]
            finally:
                cursor.close()

    def ping(self) -> None:
        """Raises if the database cannot be reached. Used by `doctor`, never on the request path."""
        with self._connection() as connection:
            cursor = connection.cursor()
            try:
                cursor.execute("SELECT 1 FROM dual")
                cursor.fetchone()
            finally:
                cursor.close()

    def connected_user(self) -> str:
        row = self.one("SELECT USER AS username FROM dual")
        return (row or {}).get("username", "")

    def close(self) -> None:
        try:
            self._pool.close(force=True)
        except Exception:  # noqa: BLE001 - closing must never raise during shutdown
            log.debug("the %s pool did not close cleanly", self.target, exc_info=True)
