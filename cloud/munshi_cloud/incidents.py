"""A small incident log kept on the shop computer, in its own file (<Munshi folder>/hub/incidents.sqlite).

It answers "what went wrong here, and when" without anyone reading log files: the shop server records every server error it
returned and every start-up failure the desktop app noticed before the server could run. The app cannot write to this file
while the server is down, so it appends one JSON line to <Munshi folder>/incidents.jsonl and the server takes those in
at its next start. Nothing here leaves the computer, and no request body, question or password is ever stored: only what
failed, where, and the error text (the same text the log would hold).
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from pathlib import Path

from aiohttp import web

log = logging.getLogger("munshi.incidents")

INCIDENTS = web.AppKey("incidents", object)
KEEP_ROWS = 2000
SCHEMA = """CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, source TEXT NOT NULL, severity TEXT NOT NULL,
    code TEXT NOT NULL, message TEXT NOT NULL, detail TEXT)"""


class IncidentLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute(SCHEMA)
        self._db.commit()

    def record(self, source: str, code: str, message: str, *, severity: str = "error", detail: str | None = None, at: float | None = None) -> None:
        """Never raises: an incident that cannot be written must not become a second incident."""
        try:
            with self._lock:
                self._db.execute("INSERT INTO incidents (at, source, severity, code, message, detail) VALUES (?,?,?,?,?,?)",
                                 (at or time.time(), source[:40], severity[:10], code[:60], message[:500], (detail or "")[:4000] or None))
                self._db.execute("DELETE FROM incidents WHERE id <= (SELECT MAX(id) FROM incidents) - ?", (KEEP_ROWS,))
                self._db.commit()
        except sqlite3.Error:
            log.warning("could not record an incident", exc_info=True)

    def recent(self, limit: int = 100) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT id, at, source, severity, code, message, detail FROM incidents ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(zip(("id", "at", "source", "severity", "code", "message", "detail"), r)) for r in rows]

    def take_in(self, jsonl: Path) -> int:
        """Move the lines the desktop app wrote while the server was not running into the log, then remove the file."""
        try:
            text = jsonl.read_text(encoding="utf-8")
        except OSError:
            return 0
        count = 0
        for line in text.splitlines():
            try:
                item = json.loads(line)
                self.record(str(item.get("source", "desktop")), str(item["code"]), str(item["message"]), severity=str(item.get("severity", "error")),
                            detail=item.get("detail"), at=float(item["at"]) if item.get("at") else None)
                count += 1
            except (ValueError, KeyError, TypeError):
                continue
        try:
            jsonl.unlink()
        except OSError:
            pass
        return count

    def close(self) -> None:
        with self._lock:
            self._db.close()


@web.middleware
async def record_server_errors(request: web.Request, handler):
    """Every 5xx on /api/ goes into the incident log: which route, the status and the message the person saw."""
    response = await handler(request)
    if response.status >= 500 and request.path.startswith("/api/") and INCIDENTS in request.app:
        message = ""
        try:
            message = json.loads(response.text or "{}").get("error", "")
        except (ValueError, AttributeError, TypeError):
            pass
        request.app[INCIDENTS].record("shop-server", f"http_{response.status}", message or f"{request.method} {request.path} answered {response.status}",
                                      detail=f"{request.method} {request.path}")
    return response


def install(app: web.Application, directory: Path) -> IncidentLog:
    """`directory` is the shop server's folder; the app's own notes are one level up."""
    incidents = IncidentLog(directory / "incidents.sqlite")
    taken = incidents.take_in(directory.parent / "incidents.jsonl")
    if taken:
        log.info("took in %d incident(s) the desktop app wrote while the server was down", taken)
    app[INCIDENTS] = incidents
    app.middlewares.insert(0, record_server_errors)

    async def close(_app):
        incidents.close()

    app.on_cleanup.append(close)
    return incidents
