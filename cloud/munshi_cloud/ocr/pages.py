"""The pages waiting to be read, one at a time, on a single background thread.

A shop computer can be a Core 2 Duo with 2 GB: only one page is ever in the reader, the queue holds the uploaded bytes (up to 15 MB
each) until their turn, and a finished page keeps only a small JPEG of the cleaned photo (for showing next to the table, and for the
optional reading by Munshi AI) plus its result. Nothing is written to disk."""

from __future__ import annotations

import itertools
import logging
import queue
import threading
import time

from . import preprocess, reader
from .engine import OcrFailed, OcrUnavailable

log = logging.getLogger("munshi.khata")

MAX_UPLOAD = 15 * 1024 * 1024
MAX_PAGES = 40
KEEP_SECONDS = 6 * 3600


class Page:
    def __init__(self, page_id: str, name: str, data: bytes, owner: str | None):
        self.id, self.name, self.data, self.owner = page_id, name, data, owner
        self.status, self.stage, self.progress, self.error, self.error_code = "queued", "Waiting", 0, "", ""
        self.result: dict | None = None
        self.preview: bytes = b""
        self.times: dict = {}
        self.created = time.time()
        self.source = "tesseract"

    def public(self, ahead: int = 0, with_result: bool = False) -> dict:
        out = {"id": self.id, "name": self.name, "status": self.status, "stage": self.stage, "progress": self.progress, "error": self.error,
               "error_code": self.error_code, "ahead": ahead, "seconds": self.times.get("total"), "source": self.source, "created": self.created,
               "summary": None}
        if self.result is not None:
            out["summary"] = {"status": self.result["status"], "rows": len(self.result["rows"]), "confidence": self.result["confidence"]}
            if with_result:
                out["result"] = self.result
        return out


class PageStore:
    def __init__(self, engine_factory):
        """`engine_factory()` returns the reader (Tesseract, or a fake in tests); it is called on the first page, so a missing install is a clear message on the page."""
        self._factory, self._engine = engine_factory, None
        self._pages: dict[str, Page] = {}
        self._queue: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._thread: threading.Thread | None = None
        self._stop = False

    # ------------------------------------------------------------ for the handlers
    def submit(self, data: bytes, name: str, owner: str | None = None) -> Page:
        """Queue one photo. Raises ImageError when the bytes are not a picture (checked from the header only: cheap)."""
        preprocess.check_header(data)
        self._expire()
        with self._lock:
            if sum(1 for p in self._pages.values() if p.status in ("queued", "reading")) >= MAX_PAGES:
                raise ValueError("There are too many pages waiting. Wait for some to finish.")
            page = Page(f"pg{int(time.time())}{next(self._ids)}", name[:120] or "page", data, owner)
            self._pages[page.id] = page
        self._queue.put(page.id)
        self._start()
        return page

    def get(self, page_id: str) -> Page | None:
        return self._pages.get(page_id)

    def listing(self) -> list[dict]:
        with self._lock:
            waiting = [p.id for p in self._pages.values() if p.status == "queued"]
            return [p.public(ahead=(waiting.index(p.id) + (1 if any(q.status == "reading" for q in self._pages.values()) else 0)) if p.id in waiting else 0)
                    for p in sorted(self._pages.values(), key=lambda p: p.created)]

    def delete(self, page_id: str) -> bool:
        with self._lock:
            page = self._pages.pop(page_id, None)
        if page is not None:
            page.data = b""
        return page is not None

    def replace_result(self, page_id: str, result: dict, source: str) -> None:
        page = self._pages.get(page_id)
        if page is not None:
            page.result, page.source, page.status = result, source, "done"

    def close(self) -> None:
        self._stop = True
        self._queue.put(None)

    # ------------------------------------------------------------ the worker
    def _expire(self) -> None:
        cutoff = time.time() - KEEP_SECONDS
        with self._lock:
            for page_id in [i for i, p in self._pages.items() if p.status in ("done", "error") and p.created < cutoff]:
                del self._pages[page_id]

    def _start(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="khata-reader", daemon=True)
                self._thread.start()

    def _engine_for(self):
        if self._engine is None:
            self._engine = self._factory()
        return self._engine

    def _run(self) -> None:
        while not self._stop:
            page_id = self._queue.get()
            if page_id is None:
                return
            page = self._pages.get(page_id)
            if page is None:                         # deleted while it waited
                continue
            page.status, page.stage, page.progress = "reading", "Starting", 5

            def note(stage: str, pct: int, page=page) -> None:
                page.stage, page.progress = stage, pct

            try:
                result, preview, times = reader.read_page(page.data, self._engine_for(), note)
                page.result, page.preview, page.times, page.status, page.progress = result, preview, times, "done", 100
            except preprocess.ImageError as exc:
                page.status, page.error, page.error_code = "error", str(exc), "bad_image"
            except OcrUnavailable as exc:
                self._engine = None
                page.status, page.error, page.error_code = "error", str(exc), "no_ocr"
            except OcrFailed as exc:
                page.status, page.error, page.error_code = "error", str(exc), "failed"
            except Exception:  # noqa: BLE001 - one bad page must not stop the queue
                log.exception("khata page could not be read")
                page.status, page.error, page.error_code = "error", "This page could not be read. Try another photo.", "failed"
            finally:
                page.data = b""                      # the uploaded photo is not kept
