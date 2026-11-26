"""A shop computer tells the Munshi server about each finished assistant request, so staff can see it in the admin portal.

The assistant runs here, so its full record (question, reply, tokens, timings, status, feedback) is written to this computer's own
database by telemetry.Telemetry. The server only sees the model proxy's per-call numbers. After every record (and again when feedback
or a spoken reply's timing arrives) this sends the row to POST /api/agent/requests with the shop's agent token.

It must never slow or fail a request: the report is built from two small reads, queued on a bounded queue, and sent by one
background thread. A failure, a full queue, or a computer that is not linked yet just drops the report.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import threading
import urllib.request

log = logging.getLogger("munshi.hub.reporter")

QUEUE_SIZE = 200
TIMEOUT_S = 10
TEXT_LIMIT = 6_000            # the server accepts up to 64 KB per report; one question and reply stay well inside it
REQUEST_FIELDS = ("id", "created_at", "channel", "route", "status", "language", "query", "output", "transcript", "interpretation", "model", "provider",
                  "input_tokens", "output_tokens", "cached_tokens", "cost_usd", "ttft_ms", "total_ms", "stt_ms", "tts_ms", "retries",
                  "needed_confirmation", "confirmation_reason", "error", "user_corrected", "feedback", "prompt_version", "user_id")
CALL_FIELDS = ("component", "provider", "model", "status", "input_tokens", "output_tokens", "ttft_ms", "total_ms", "retries", "cost_usd", "error")


def link() -> tuple[str, str, str] | None:
    """(server address, agent id, agent token) when this computer is linked to a Munshi account, read from the environment each time."""
    base, agent_id, token = (os.environ.get(k, "").strip() for k in ("MUNSHI_CLOUD_URL", "MUNSHI_CLOUD_AGENT_ID", "MUNSHI_CLOUD_AGENT_TOKEN"))
    return (base.rstrip("/"), agent_id, token) if base and agent_id and token else None


class RequestReporter:
    def __init__(self, telemetry, store, queue_size: int = QUEUE_SIZE):
        self.telemetry, self.store = telemetry, store
        self.queued: queue.Queue[dict | None] = queue.Queue(maxsize=queue_size)
        self.sent = self.dropped = 0
        self._worker = threading.Thread(target=self._drain, name="munshi-report", daemon=True)
        self._worker.start()

    def report(self, request_id: str) -> None:
        """Queue one request's current record. Called from Telemetry after it writes or updates the row. Never raises."""
        if link() is None:
            return
        try:
            payload = self._payload(request_id)
            if payload is not None:
                self.queued.put_nowait(payload)
        except queue.Full:
            self.dropped += 1
        except Exception:  # noqa: BLE001
            log.debug("could not build the request report", exc_info=True)

    def _payload(self, request_id: str) -> dict | None:
        row = self.telemetry.store._one("SELECT * FROM ai_requests WHERE id = ?", (request_id,))
        if row is None:
            return None
        request = {k: row.get(k) for k in REQUEST_FIELDS}
        for key in ("query", "output", "transcript", "interpretation"):
            if isinstance(request.get(key), str):
                request[key] = request[key][:TEXT_LIMIT]
        user = self.store.get_user(row["user_id"]) if row.get("user_id") else None
        request["user_label"] = (user or {}).get("username")
        calls = self.telemetry.store._all("SELECT * FROM ai_calls WHERE request_id = ? ORDER BY id LIMIT 30", (request_id,))
        return {"request": request, "calls": [{k: c.get(k) for k in CALL_FIELDS} for c in calls]}

    def _drain(self) -> None:
        while True:
            payload = self.queued.get()
            try:
                if payload is None:
                    return
                self._send(payload)
            except Exception:  # noqa: BLE001 - dropped, by design
                self.dropped += 1
                log.debug("a request report was dropped", exc_info=True)
            finally:
                self.queued.task_done()

    def _send(self, payload: dict) -> None:
        target = link()
        if target is None:
            return
        base, agent_id, token = target
        req = urllib.request.Request(base + "/api/agent/requests", data=json.dumps(payload, default=str).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "X-Munshi-Agent": agent_id, "Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:        # noqa: S310 - the address is the Munshi server this computer was linked to
            resp.read()
        self.sent += 1

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait until everything queued has been sent or dropped (tests, and shutdown)."""
        done = threading.Event()
        threading.Thread(target=lambda: (self.queued.join(), done.set()), daemon=True).start()
        return done.wait(timeout)

    def close(self) -> None:
        self.flush(2.0)
        try:
            self.queued.put_nowait(None)
        except queue.Full:
            pass


def install_reporter(app) -> RequestReporter | None:
    """Hook a shop computer's telemetry up to the reporter. Does nothing on the Munshi server itself."""
    from ..api import SHOP, STORE, TELEMETRY

    if app[SHOP].role == "cloud":
        return None
    reporter = RequestReporter(app[TELEMETRY], app[STORE])
    app[TELEMETRY].on_change = reporter.report

    async def stop(_app):
        await asyncio.to_thread(reporter.close)

    try:
        app.on_cleanup.append(stop)
    except RuntimeError:        # an app that is already running cannot take a new hook; the worker is a daemon thread
        pass
    return reporter
