"""The Logs database behind a bounded queue.

AI usage, observability and the query log are evidence, not part of serving a request. In production they live in a second
Oracle database (munshi-logs), and the one rule that matters is: **a logs outage must never break a login or an AI answer.**

So every write goes onto a bounded in-memory queue and is applied by one background thread. If the queue is full, or the
database is unreachable, rows are dropped and counted, and the request carries on. Reads go straight to the database and
return nothing rather than raising, because the only readers are dashboards.

The object mimics Store's surface (`extend`, `_tx`, `_one`, `_all`), so Telemetry and the observability Recorder take it
without changes. Two operations need a real answer from the database and say so by using `sync_tx` instead: marking feedback
(which reports whether a row matched) and purging old rows (which reports how many went).

In development there is no separate logs database and none of this is used: Telemetry keeps writing to the single store.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from contextlib import contextmanager

log = logging.getLogger("munshi.logstore")

QUEUE_SIZE = 2000              # about a minute of heavy traffic; beyond that the oldest rows are worth less than the memory
FLUSH_TIMEOUT_S = 5.0
_COMPLAIN_EVERY_S = 60.0


class _Buffer:
    """Collects the statements of one transaction so they can be applied later, off the request thread."""

    def __init__(self, rowcount: int = -1):
        self.statements: list[tuple[str, tuple]] = []
        self.rowcount = rowcount      # -1: unknown, the statement has not run yet. 0: it could not run at all.

    def execute(self, sql: str, params=()):
        self.statements.append((sql, tuple(params)))
        return self


class LogStore:
    """Writes are queued; reads are direct and forgiving. Never raises into a request."""

    def __init__(self, db, queue_size: int = QUEUE_SIZE):
        self.db = db
        self.queued: queue.Queue[list[tuple[str, tuple]] | None] = queue.Queue(maxsize=queue_size)
        self.dropped = 0
        self.failed = 0
        self._complained_at = 0.0
        self._closed = False
        self._worker = threading.Thread(target=self._drain, name="munshi-logs", daemon=True)
        self._worker.start()

    # ---------------------------------------------------------------- background writer
    def _drain(self) -> None:
        while True:
            batch = self.queued.get()
            try:
                if batch is None:
                    return
                with self.db.tx() as cursor:
                    for sql, params in batch:
                        cursor.execute(sql, params)
            except Exception:  # noqa: BLE001 - a logs failure is reported, never raised at the caller
                self.failed += 1
                self._complain("the logs database rejected a batch")
            finally:
                self.queued.task_done()

    def _complain(self, message: str) -> None:
        now = time.monotonic()
        if now - self._complained_at > _COMPLAIN_EVERY_S:
            self._complained_at = now
            log.warning("%s (dropped=%d failed=%d)", message, self.dropped, self.failed, exc_info=True)

    # ---------------------------------------------------------------- Store's surface
    @property
    def dialect(self) -> str:
        return getattr(self.db, "dialect", "unknown")

    def add_columns_if_missing(self, table: str, columns: dict[str, str]) -> None:
        """CHECK that the columns are there. Never add them.

        On the Core and Logs databases the application user holds no DDL rights at all -- the tables belong to a
        schema owner that nothing can log in as. So the ALTER TABLE that Store runs here would be refused even if it
        were attempted, and attempting it is how this crashed on the VM in the first place: LogStore simply had no
        such method.

        A missing column is a real problem, but it is a deployment problem: the fix is to run db-migrate, not to let
        the server rewrite its own schema at start-up. So it is reported once, by name, with the command to run, and
        the server carries on. A logs column that is absent costs some observability; a server that will not start
        costs the shop its till."""
        reader = getattr(self.db, "columns", None)
        if reader is None:
            log.debug("the logs database cannot list its columns; not checking %s", table)
            return
        try:
            present = {name.lower() for name in reader(table)}
        except Exception:  # noqa: BLE001 - an unreachable logs database is not a reason to refuse to start
            self._complain(f"could not read the columns of {table} to check the schema")
            return
        missing = [name for name in columns if name.lower() not in present]
        if missing:
            log.warning(
                "the logs database is behind this version of Munshi: %s is missing %s. "
                "Usage logging will drop those values until you run: python -m munshi_cloud db-migrate --target logs",
                table, ", ".join(sorted(missing)),
            )

    def extend(self, schema: str) -> None:
        try:
            self.db.extend(schema)
        except Exception:  # noqa: BLE001
            self._complain("the logs database could not accept a schema")

    @contextmanager
    def _tx(self):
        """Collect the statements and hand them to the writer thread. Nothing has run when the block ends."""
        buffer = _Buffer()
        yield buffer
        if not buffer.statements:
            return
        try:
            self.queued.put_nowait(buffer.statements)
        except queue.Full:
            self.dropped += 1
            self._complain("the logs queue is full")

    @contextmanager
    def sync_tx(self):
        """For the two callers that need the real row count. Still never raises: when the database is unreachable the
        caller gets a cursor that accepts statements and reports nothing changed, which is the truth."""
        try:
            transaction = self.db.tx()
            cursor = transaction.__enter__()
        except Exception:  # noqa: BLE001
            self.failed += 1
            self._complain("a direct write to the logs database failed")
            yield _Buffer(rowcount=0)          # nothing ran, so nothing changed -- which is what a caller counting rows needs
            return
        try:
            yield cursor
        except BaseException as exc:
            if not transaction.__exit__(type(exc), exc, exc.__traceback__):
                raise
            return
        try:
            transaction.__exit__(None, None, None)
        except Exception:  # noqa: BLE001
            self.failed += 1
            self._complain("a direct write to the logs database failed")

    def _one(self, sql: str, params=()) -> dict | None:
        try:
            return self.db.one(sql, params)
        except Exception:  # noqa: BLE001
            self._complain("a read from the logs database failed")
            return None

    def _all(self, sql: str, params=()) -> list[dict]:
        try:
            return self.db.all(sql, params)
        except Exception:  # noqa: BLE001
            self._complain("a read from the logs database failed")
            return []

    # ---------------------------------------------------------------- lifecycle
    def flush(self, timeout: float = FLUSH_TIMEOUT_S) -> bool:
        """Wait for the queue to empty. True when it did; used by `doctor` and at shutdown."""
        deadline = time.monotonic() + timeout
        while not self.queued.empty() and time.monotonic() < deadline:
            time.sleep(0.02)
        return self.queued.empty()

    def health(self) -> dict:
        return {"queued": self.queued.qsize(), "dropped": self.dropped, "failed": self.failed}

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.flush()
        try:
            self.queued.put_nowait(None)
        except queue.Full:
            pass
        self._worker.join(timeout=FLUSH_TIMEOUT_S)
        self.db.close()
