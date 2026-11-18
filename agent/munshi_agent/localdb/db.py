"""The shop's own database: an encrypted SQLite file on the shop PC that the customer owns (product plan 04 section 3).

Opened with SQLCipher when it is installed. Without it the file is plain SQLite, which is allowed only when the caller says so
explicitly (development, tests) and which `encryption` reports, so the interface can warn the owner.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import schema
from .keys import KeyFile

try:
    import sqlcipher3
except ImportError:   # pragma: no cover - depends on the installation
    sqlcipher3 = None


class EncryptionUnavailable(RuntimeError):
    pass


class ShopDatabase:
    def __init__(self, path: str | Path, key: bytes | None, *, allow_plaintext: bool = False, create: bool = True):
        self.path = Path(path)
        if not create and not self.path.exists():
            raise FileNotFoundError(str(self.path))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if key is not None and sqlcipher3 is None:
            raise EncryptionUnavailable("The database encryption component (sqlcipher3) is not installed.")
        if key is None and not allow_plaintext:
            raise EncryptionUnavailable("Refusing to open the shop database without a key. Plain files are only for development.")
        self.encryption = "sqlcipher" if key is not None else "none"
        self._key = key                                     # kept only to open read-only connections for the POS agent
        driver = sqlcipher3 if key is not None else sqlite3
        self._conn = driver.connect(str(self.path), check_same_thread=False, isolation_level=None)
        if key is not None:
            self._conn.execute(f"PRAGMA key = \"x'{key.hex()}'\"")           # raw key: no passphrase derivation to attack
        self._conn.row_factory = driver.Row
        self._lock = threading.Lock()
        try:
            self._conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except Exception as exc:  # noqa: BLE001 - a wrong key and a corrupt file look the same, and both must stop here
            self._conn.close()
            raise EncryptionUnavailable("The database could not be opened: wrong key, or the file is damaged.") from exc
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")        # a shop ledger: durability over speed
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._migrate()

    @classmethod
    def open_with_keyfile(cls, directory: str | Path, *, allow_plaintext: bool = False) -> tuple["ShopDatabase", str | None]:
        """Open (or on first use create) <directory>/shop.db with its key file. Returns (database, recovery_key); the recovery key is
        not None only on creation and must be shown to the owner then, because it is never stored."""
        directory = Path(directory)
        keyfile, recovery = KeyFile(directory / "keys.json"), None
        if sqlcipher3 is None and allow_plaintext:
            return cls(directory / "shop.db", None, allow_plaintext=True), None
        if keyfile.exists():
            key = keyfile.database_key()
        else:
            key, recovery = keyfile.create()
        return cls(directory / "shop.db", key), recovery

    def _migrate(self) -> None:
        with self._lock:
            self._conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY, applied_at REAL NOT NULL)")
            done = {r[0] for r in self._conn.execute("SELECT version FROM schema_version")}
            for version, script in schema.MIGRATIONS:
                if version in done:
                    continue
                self._conn.executescript(script)
                self._conn.execute("INSERT INTO schema_version VALUES (?, ?)", (version, time.time()))

    @property
    def schema_version(self) -> int:
        return self.one("SELECT MAX(version) AS v FROM schema_version")["v"]

    @contextmanager
    def tx(self):
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def one(self, sql: str, params=()) -> dict | None:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def audit(self, action: str, detail: str = "", actor: str | None = None) -> None:
        with self.tx() as c:
            c.execute("INSERT INTO local_audit (at, actor, action, detail) VALUES (?,?,?,?)", (time.time(), actor, action, detail[:2000]))

    @contextmanager
    def reader(self):
        """A separate, read-only connection to this database, for the POS agent's queries.

        The agent's authorizer and query_only protect the data; a connection of its own also keeps its long reads from
        holding the lock that the app's writes need. It is opened and closed per use."""
        driver = sqlcipher3 if self._key is not None else sqlite3
        conn = driver.connect(str(self.path), check_same_thread=False)
        try:
            if self._key is not None:
                conn.execute(f"PRAGMA key = \"x'{self._key.hex()}'\"")
            conn.execute("PRAGMA query_only = ON")
            conn.execute("PRAGMA trusted_schema = OFF")
            yield conn
        finally:
            conn.close()

    def checkpoint_and_close(self) -> None:
        with self._lock:
            try:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                self._conn.close()

    close = checkpoint_and_close
