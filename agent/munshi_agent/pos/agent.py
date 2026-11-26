"""PosAgent: the one object the shop server holds to read the shop's POS data.

It replaces the old connector agent, which ran as its own service and reached the shop server over a WebSocket. This
lives inside the shop server process (the hub) on the shop's computer, so there is no second process, no port and
no connection to keep alive -- the desktop app and a paired phone already talk to the hub.

What it does:
  * knows where the shop's data is: the shop's own Munshi database (default and custom tables, imported CSV), or an
    existing POS file the owner pointed at (NexoPOS or any other SQLite POS);
  * keeps that database's schema profile and the mapping the owner confirmed, and notices when the schema changes;
  * answers the fixed screens (`query`) from the mapping with no model at all;
  * answers free-text questions (`ask`) with the model, through the Munshi cloud's AI proxy.

Everything it remembers is in one folder on the shop PC: the source, the tables the owner allowed, the mapping, the
glossary and the schema index. None of it leaves the computer.
"""

from __future__ import annotations

import json
import threading
import time
from contextlib import AbstractContextManager
from datetime import date
from pathlib import Path
from typing import Callable

from munshi_protocol import AgentError, AgentUnavailable, SpecError, validate_spec

from . import derive, nl2sql, scan
from . import mapping as M
from . import profile as P
from .executor import Executor, QueryTimeout, Unavailable
from .rag import LocalEmbedder, Rag, build_docs

SCHEMA_CHECK_EVERY_S = 30.0


class PosAgent:
    def __init__(self, directory: Path, *, chat: Callable[..., str] | None = None,
                 shop_reader: Callable[[], AbstractContextManager] | None = None, embedder=None):
        """`chat` is the cloud AI proxy (None: free-text questions are unavailable, the fixed screens still work).
        `shop_reader` opens a read-only connection to the shop's own Munshi database, when there is one."""
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.chat, self.shop_reader = chat, shop_reader
        self._embedder = embedder
        self._lock = threading.Lock()
        self._checked_at = 0.0
        self.rag = Rag(self.directory / "rag.json")
        self.rag.load()
        self.state = self._load()

    # ---------------------------------------------------------------- state on disk
    @property
    def _state_path(self) -> Path:
        return self.directory / "state.json"

    def _load(self) -> dict:
        if self._state_path.exists():
            return json.loads(self._state_path.read_text(encoding="utf-8"))
        return {"source": None, "tables": [], "mapping": None, "profile": None, "glossary": ""}

    def _save(self) -> None:
        tmp = self._state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state), encoding="utf-8")
        tmp.replace(self._state_path)

    @property
    def embedder(self):
        if self._embedder is None:
            self._embedder = LocalEmbedder()
        return self._embedder

    # ---------------------------------------------------------------- the source
    def connector(self) -> Callable[[], AbstractContextManager]:
        source = self.state.get("source")
        if not source and self.shop_reader is not None:       # an owner who never chose a POS uses Munshi's own records
            self.use("shop")
            source = self.state["source"]
        if not source:
            raise AgentUnavailable()
        if source["kind"] == "shop":
            if self.shop_reader is None:
                raise AgentUnavailable()
            return self.shop_reader
        path = Path(source["path"])
        if not path.is_file():
            raise AgentUnavailable()
        return lambda: P.readonly(path)

    def candidates(self, max_seconds: float = 30) -> dict:
        """POS files found on this computer, for the owner to choose from. Table names only are read."""
        found = scan.scan(max_seconds=max_seconds)
        if self.shop_reader is not None:
            found["candidates"].insert(0, {"path": None, "kind": "shop", "score": None, "label": "Munshi's own shop database"})
        return found

    def use(self, kind: str, path: str | None = None) -> dict:
        """Point the agent at a database: kind 'shop' (Munshi's own) or 'file' (an existing POS file)."""
        if kind not in ("shop", "file"):
            raise AgentError("bad_source", "Choose Munshi's own database or a POS file.")
        if kind == "file":
            resolved = Path(path or "").expanduser()
            if not resolved.is_file() or scan.sqlite_score(resolved) < 0:
                raise AgentError("bad_source", "That is not a SQLite database Munshi can read.")
            source = {"kind": "file", "path": str(resolved.resolve())}
        else:
            if self.shop_reader is None:
                raise AgentError("bad_source", "Munshi's own shop database is not available on this computer.")
            source = {"kind": "shop", "path": None}
        with self._lock:
            changed = source != self.state.get("source")
            self.state["source"] = source
            if changed:
                self.state.update(mapping=None, tables=[], profile=None)
                self.rag.clear()
            self._save()
        return self.refresh(force=True)

    # ---------------------------------------------------------------- schema and mapping
    def refresh(self, force: bool = False) -> dict:
        """Re-read the schema. A new database gets a suggested mapping; a changed one gets its mapping re-checked and
        held for review. Returns the mapping view. Cheap when nothing changed, and at most every 30 seconds."""
        if not force and time.monotonic() - self._checked_at < SCHEMA_CHECK_EVERY_S and self.state.get("profile"):
            return self.mapping_view()
        with self.connector()() as conn:
            prof = P.introspect(conn, row_counts=force or not self.state.get("profile"))
        with self._lock:
            old = self.state.get("profile")
            current = self.state.get("mapping") or {}
            held = bool(current.get("stale") and current.get("template") == "munshi_default")     # one that an earlier version left held for review
            if old and old["fingerprint"] == prof["fingerprint"] and not force and not held:
                self._checked_at = time.monotonic()
                return self.mapping_view()
            if old and not force:
                prof = {**prof, "tables": [{**t, "row_count": (P.table(old, t["name"]) or {}).get("row_count")} for t in prof["tables"]]}
            mapping = self.state.get("mapping")
            self.state["mapping"] = M.refresh(mapping, prof) if mapping else M.suggest(prof)
            self.state["profile"] = prof
            names = [t["name"] for t in prof["tables"]]
            self.state["tables"] = [t for t in self.state.get("tables") or [] if t in names]
            self._checked_at = time.monotonic()
            self._save()
        return self.mapping_view()

    def mapping_view(self) -> dict:
        """What the review screen shows: every concept, its table and fields with confidence, what is holding each back,
        and which screens are available and why not."""
        mapping, prof = self.state.get("mapping"), self.state.get("profile")
        if not mapping or not prof:
            return {"connected": False, "source": self.state.get("source"), "concepts": {}, "datasets": {}, "unavailable": {}}
        built = derive.build(mapping, date.today())
        from .concepts import CONCEPTS

        concepts = {}
        for name, concept in CONCEPTS.items():
            entry = mapping["concepts"].get(name)
            concepts[name] = {"label": concept.label, "description": concept.description, **M.concept_status(mapping, name),
                              "table": entry["table"] if entry else None, "filters": entry["filters"] if entry else [],
                              "fields": {f.name: {"label": f.description, "required": f.required, "kind": f.kind,
                                                  **((entry or {}).get("fields", {}).get(f.name) or {"source": None})}
                                         for f in concept.fields}}
        return {"connected": True, "source": self.state.get("source"), "template": mapping.get("template"),
                "stale": bool(mapping.get("stale")), "revision": mapping.get("revision", 0),
                "confirmed_at": mapping.get("confirmed_at"), "problems": mapping.get("problems", []),
                "concepts": concepts, "datasets": sorted(built.sql), "unavailable": built.unavailable,
                "tables": [{"name": t["name"], "rows": t["row_count"], "columns": [c["name"] for c in t["columns"]]}
                           for t in prof["tables"]],
                "allowed_tables": self.state.get("tables") or []}

    def confirm_mapping(self, edits: dict | None = None) -> dict:
        with self._lock:
            if not self.state.get("mapping"):
                raise AgentError("not_connected", "Choose the shop's database first.")
            try:
                self.state["mapping"] = M.confirm(self.state["mapping"], self.state["profile"], edits)
            except M.MappingError as exc:
                raise AgentError("bad_mapping", str(exc)) from exc
            self._save()
        return self.mapping_view()

    # ---------------------------------------------------------------- the fixed screens
    def is_online(self) -> bool:
        try:
            self.connector()
        except AgentUnavailable:
            return False
        return bool(self.state.get("mapping"))

    def available(self) -> dict[str, list[str]]:
        mapping = self.state.get("mapping")
        if mapping and mapping.get("stale") and mapping.get("template") == "munshi_default":
            self.refresh()              # a mapping an earlier version left held for review heals on the first question, not on the next screen
            mapping = self.state.get("mapping")
        return derive.available(mapping) if mapping else {}

    def query(self, spec: dict, today: date | None = None) -> dict:
        """A fixed-screen query, answered from the mapping with no model. The same reply shape the screens always had."""
        connect = self.connector()
        try:
            validate_spec(spec)
        except SpecError as exc:
            raise AgentError("rejected", str(exc)) from exc
        self.refresh()
        mapping = self.state.get("mapping")
        if not mapping:
            raise AgentUnavailable()
        try:
            result = Executor(connect, mapping).run(spec, today)
        except Unavailable as exc:
            raise AgentError("unmapped", str(exc)) from exc
        except QueryTimeout as exc:
            raise AgentError("timeout", "Query took too long.") from exc
        except SpecError as exc:
            raise AgentError("rejected", str(exc)) from exc
        return {"type": "result", "columns": result.columns, "rows": result.rows, "truncated": result.truncated,
                "elapsed_ms": result.elapsed_ms}

    # ---------------------------------------------------------------- free-text questions
    def allow_tables(self, tables: list[str]) -> dict:
        """The tables free-text questions may read, chosen by the owner. Builds the schema index (metadata only)."""
        prof = self.state.get("profile")
        if not prof:
            raise AgentError("not_connected", "Choose the shop's database first.")
        names = {t["name"] for t in prof["tables"]}
        chosen = [t for t in tables if t in names]
        if not chosen:
            raise AgentError("bad_tables", "Choose at least one table.")
        docs = build_docs(prof, chosen)
        vectors = self.embedder([d["text"] for d in docs]) if docs else []
        with self._lock:
            self.rag.set({"fingerprint": prof["fingerprint"], "tables": chosen}, docs, vectors)
            self.state["tables"] = chosen
            self._save()
        return {"tables": chosen, "documents": len(docs), "embedder": self.embedder.name}

    def ask(self, question: str) -> dict:
        if self.chat is None:
            raise AgentError("no_model", "Questions in your own words need this computer linked to your Munshi account.")
        connect = self.connector()
        self.refresh()
        tables = self.state.get("tables") or []
        if not tables:
            raise AgentError("bad_tables", "Choose which tables Munshi may read, in the shop data settings.")
        try:
            return nl2sql.ask(question, prof=self.state["profile"], rag=self.rag, embed=self.embedder, chat=self.chat,
                              connect=connect, allowed=tables, glossary=self.state.get("glossary") or "")
        except nl2sql.Refused as exc:
            raise AgentError("refused", str(exc)) from exc

    def feedback(self, question: str, sql: str) -> None:
        """A thumbs-up: keep this question and its SQL as a verified example for next time (the zip's behaviour)."""
        nl2sql.safe(sql, self.state.get("tables") or [])
        self.rag.add_example(question, sql, self.embedder([question])[0])

    def set_glossary(self, text: str) -> None:
        with self._lock:
            self.state["glossary"] = (text or "")[:4000]
            self._save()

    def status(self) -> dict:
        view = self.mapping_view()
        return {"connected": view["connected"], "source": view.get("source"), "online": self.is_online(),
                "datasets": view.get("datasets", []), "unavailable": view.get("unavailable", {}),
                "needs_review": view.get("stale") or any(c["status"] == "needs_review" for c in view.get("concepts", {}).values()),
                "tables_allowed": len(self.state.get("tables") or []), "questions": self.chat is not None,
                "glossary": self.state.get("glossary") or ""}
