"""Loopback setup UI. Each operation needs a fresh, scoped, expiring approval."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import secrets
import sqlite3
import time
from dataclasses import asdict, replace
from pathlib import Path
from urllib.parse import urlparse

from aiohttp import web
from munshi_protocol import DATASETS

from .adapters import MappedExecutor, load_adapter, suggest_mapping, validate_mapping
from .config import ConfigStore, atomic_write
from .discovery import connect_database, inspect_schema, inspect_source, sample_table, scan_folder, schema_hash
from .mapping_llm import MappingLLM

STATE = web.AppKey("local_setup", object)
APPROVAL_SECONDS = 60


class SetupSession:
    def __init__(self, store: ConfigStore, llm=None):
        self.store = store
        self.llm = llm or MappingLLM()
        self.token = secrets.token_urlsafe(32)
        self.lock = asyncio.Lock()
        self.pending = {}
        self.events = []
        self.scan = None
        self.database = None
        self.schema = None
        self.mapping = None
        self.adapter = None
        self.usage = []
        self.client = None
        self.client_task = None
        self.cloud_error = None

    def state(self) -> dict:
        now = time.monotonic()
        for key, request in list(self.pending.items()):
            if request["expires"] <= now:
                self.pending.pop(key)
                if (future := request.get("future")) is not None and not future.done():
                    future.set_result(False)
                self.audit(request, "expired")
        return {"scan": self.scan, "database": self.database, "schema": self.schema, "mapping": self.mapping,
                "saved": self.adapter is not None, "approved_mapping": self.adapter["mapping"] if self.adapter else {},
                "ai": self.llm.status(), "usage": self.usage,
                "pending": [{"id": key, "action": value["action"], "description": value["description"],
                             "details": value["display"], "expires_in": max(0, int(value["expires"] - now))}
                            for key, value in self.pending.items()],
                "events": self.events[-30:], "cloud_connected": bool(self.client and self.client.connected.is_set()),
                "cloud_error": self.cloud_error,
                "catalog": {name: {"description": d.description, "columns": [{"name": c.name, "description": c.description} for c in d.columns]} for name, d in DATASETS.items()}}

    def audit(self, request: dict, outcome: str) -> None:
        # Never persist source, records, credential values or query filter values in the log.
        event = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "action": request["action"],
                 "outcome": outcome, "scope_hash": hashlib.sha256(json.dumps(request["payload"], sort_keys=True).encode()).hexdigest()}
        self.events.append(event)
        self.events = self.events[-100:]
        self.store.home.mkdir(parents=True, exist_ok=True)
        with (self.store.home / "discovery-audit.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(event) + "\n")

    def require(self, name: str):
        value = getattr(self, name)
        if value is None:
            raise ValueError(f"Complete and approve the {name} step first.")
        return value

    def propose(self, action: str, payload: dict) -> dict:
        self.state()  # expire old approvals without doing any discovery
        if len(self.pending) >= 10:
            raise ValueError("Finish or cancel the pending requests first.")
        if not isinstance(payload, dict):
            raise ValueError("Action details must be an object.")
        payload = copy.deepcopy(payload)
        display = copy.deepcopy(payload)
        if action == "scan":
            if not isinstance(payload.get("folder"), str) or not payload["folder"].strip():
                raise ValueError("Enter the POS installation folder to search.")
            description = "Search file names under this folder (up to 6 levels and 5,000 entries)? File contents stay closed."
        elif action == "source":
            scan = self.require("scan")
            if not isinstance(payload.get("paths"), list) or not 1 <= len(payload["paths"]) <= 5 or any(p not in {s["path"] for s in scan["sources"]} for p in payload["paths"]):
                raise ValueError("Choose up to five discovered source files.")
            description = "Read up to 32 KB of each selected code file locally to identify tables, classes and functions? No code is run or uploaded."
        elif action == "connect":
            scan = self.require("scan")
            if payload.get("path") not in {d["path"] for d in scan["databases"]}:
                raise ValueError("Choose a database from the approved search results.")
            description = "Open this database in read-only mode and check its format? No customer rows will be read."
        elif action == "schema":
            display = {"database": self.require("database")["path"]}
            description = "Read table names, column types, indexes and relationships locally? No records or row counts will be read."
        elif action in {"sample", "count"}:
            schema = self.require("schema")
            if payload.get("table") not in {t["name"] for t in schema["tables"]}:
                raise ValueError("Choose a table from the inspected schema.")
            description = ("Read at most 3 sample rows from this table, with common personal fields masked? Results stay on this computer."
                           if action == "sample" else "Count records in this one table? The count stays on this computer.")
            display["database"] = self.database["path"]
        elif action in {"suggest", "ai"}:
            schema = self.require("schema")
            description = "Suggest column mappings locally from table and column names? You must review them before saving."
            display = {"database": self.database["path"], "tables": [t["name"] for t in schema["tables"]]}
            if action == "ai":
                status = self.llm.status()
                if not status["available"]:
                    raise ValueError("The mapping AI API is not configured. Use local suggestions or configure the agent environment.")
                description = "Send this schema (table/column names, types, indexes and relationships) to the AI provider for mapping suggestions? No rows, source code, paths or database credentials are sent."
                display = {**status, "schema": schema}
        elif action == "save":
            schema = self.require("schema")
            payload = {"mapping": validate_mapping(payload.get("mapping"), schema)}
            display = {"file": str(self.store.home / "adapter.json"), **payload}
            description = "Approve these mappings and save the adapter on this computer? Verify meanings, PKR amounts, YYYY-MM-DD dates and which rows belong in each dataset. Unmapped fields will be unavailable."
        elif action == "resume":
            description = "Load the previously saved adapter from this computer? Database records will stay closed."
            display = {"file": str(self.store.home / "adapter.json")}
        elif action == "query":
            adapter = self.require("adapter")
            MappedExecutor(adapter).compile(payload.get("spec"))
            description = "Run this one read-only query on the approved database? Results stay in this local setup screen."
            display["database"] = adapter["database"]["path"]
        elif action == "enroll":
            self.require("adapter")
            parsed = urlparse(str(payload.get("cloud", "")))
            if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}):
                raise ValueError("Use HTTPS for your Munshi server (HTTP is allowed only on this computer).")
            if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
                raise ValueError("Enter just the Munshi server origin, without credentials or a path.")
            if not isinstance(payload.get("code"), str) or not payload["code"].strip():
                raise ValueError("Enter the one-time enrollment code from your Munshi administrator.")
            display = {"cloud": payload["cloud"], "code": "[one-time code hidden]", "settings": str(self.store.home)}
            description = "Send the enrollment code to this server and save this agent's connection settings locally? This replaces enrollment settings in this agent folder. No schema or rows are sent."
        elif action == "cloud":
            self.require("adapter")
            description = "Connect this enrolled agent outward to its saved Munshi server? Each requested database query will need your approval here before rows are sent to Munshi and its configured AI."
            display = {"settings": str(self.store.config_path), "adapter": str(self.store.home / "adapter.json")}
        else:
            raise ValueError("Unknown discovery action.")
        key = secrets.token_urlsafe(18)
        self.pending[key] = {"action": action, "payload": payload, "display": display, "description": description,
                             "expires": time.monotonic() + APPROVAL_SECONDS}
        return next(p for p in self.state()["pending"] if p["id"] == key)

    async def decide(self, key: str, allow: bool) -> dict:
        async with self.lock:
            request = self.pending.pop(key, None)  # single-use even on failure or denial
            if request is None:
                raise ValueError("This approval expired, was cancelled, or was already used.")
            if request["expires"] <= time.monotonic():
                allow = False
            if (future := request.get("future")) is not None:
                self.audit(request, "approved" if allow else "denied")
                if not future.done():
                    future.set_result(allow)
                return {"approved": allow}
            self.audit(request, "approved" if allow else "denied")
            if not allow:
                return {"approved": False}
            # No other outstanding approval may survive a state-changing operation.
            if request["action"] in {"scan", "connect", "schema", "save", "resume", "enroll"}:
                await self.stop_cloud()
                self.clear_pending()
            try:
                result = await self.execute(request["action"], request["payload"])
            except Exception:
                self.audit(request, "failed")
                raise
            self.audit(request, "completed")
            return {"approved": True, "result": result}

    async def execute(self, action: str, data: dict):
        if action == "scan":
            self.database = self.schema = self.mapping = self.adapter = None
            self.scan = None
            self.scan = await asyncio.to_thread(scan_folder, data["folder"])
            return self.scan
        if action == "source":
            return await asyncio.to_thread(inspect_source, Path(self.scan["root"]), data["paths"])
        if action == "connect":
            self.database = self.schema = self.mapping = self.adapter = None
            self.database = await asyncio.to_thread(connect_database, Path(self.scan["root"]), data["path"])
            return self.database
        if action == "schema":
            self.schema = self.mapping = self.adapter = None
            self.schema = await asyncio.to_thread(inspect_schema, self.database)
            return self.schema
        if action in {"sample", "count"}:
            return await asyncio.to_thread(sample_table, self.database, self.schema, data["table"], count=action == "count")
        if action == "suggest":
            self.mapping = suggest_mapping(self.schema)
            return {"mapping": self.mapping, "source": "local rules (no model call)"}
        if action == "ai":
            result = await self.llm.suggest(self.schema)
            self.mapping = result["mapping"]
            self.usage.append({"model": result["model"], **result["usage"]})
            return result
        if action == "save":
            adapter = {"version": 1, "approved": True, "database": self.database, "schema": self.schema,
                       "schema_hash": schema_hash(self.schema), "mapping": validate_mapping(data["mapping"], self.schema)}
            self.store.home.mkdir(parents=True, exist_ok=True)
            atomic_write(self.store.home / "adapter.json", json.dumps(adapter, indent=2).encode())
            self.adapter = adapter
            self.mapping = adapter["mapping"]
            return {"saved": True, "datasets": list(self.mapping), "file": str(self.store.home / "adapter.json")}
        if action == "resume":
            self.adapter = None
            adapter = load_adapter(str(self.store.home / "adapter.json"))
            self.adapter, self.database, self.schema, self.mapping = adapter, adapter["database"], adapter["schema"], adapter["mapping"]
            return {"loaded": True, "datasets": list(self.mapping), "note": "The schema will be checked again before any approved query runs."}
        if action == "query":
            return asdict(await asyncio.to_thread(MappedExecutor(self.adapter).run, data["spec"]))
        if action == "enroll":
            from .__main__ import enroll
            try:
                await asyncio.to_thread(enroll, self.store, data["cloud"], data["code"], self.database["path"], str(self.store.home / "adapter.json"))
            except SystemExit as exc:
                raise ValueError("Enrollment failed. Check the server and one-time code.") from exc
            return {"enrolled": True}
        if action == "cloud":
            from .client import AgentClient
            await self.stop_cloud()
            config = self.store.load()
            if Path(config.db_path).resolve() != Path(self.database["path"]).resolve():
                raise ValueError("The enrolled database differs from this adapter. Enroll this connection first.")
            self.client = AgentClient(self.store, replace(config, adapter_path=str(self.store.home / "adapter.json")), approval_callback=self.approve_remote_query)
            self.cloud_error = None
            self.client_task = asyncio.create_task(self.run_cloud())
            return {"connecting": True}
        raise ValueError("Unknown action.")

    async def run_cloud(self):
        try:
            await self.client.run_forever()
        except asyncio.CancelledError:
            raise
        except Exception:
            self.cloud_error = "Connection stopped. Check enrollment, owner discovery permission and server availability."

    async def approve_remote_query(self, spec: dict) -> bool:
        if len(self.pending) >= 10:
            return False
        key = secrets.token_urlsafe(18)
        future = asyncio.get_running_loop().create_future()
        request = {"action": "cloud_query", "payload": {"spec": copy.deepcopy(spec)}, "display": {"spec": copy.deepcopy(spec), "server": self.client.config.cloud_url},
                   "description": "Allow this one query and send its results to your Munshi server and its configured AI? Check the requested fields and filters.",
                   "expires": time.monotonic() + APPROVAL_SECONDS, "future": future}
        self.pending[key] = request
        try:
            return await asyncio.wait_for(future, APPROVAL_SECONDS)
        except asyncio.TimeoutError:
            self.audit(request, "expired")
            return False
        finally:
            self.pending.pop(key, None)

    def clear_pending(self):
        for request in self.pending.values():
            self.audit(request, "cancelled")
            if (future := request.get("future")) is not None and not future.done():
                future.set_result(False)
        self.pending.clear()

    async def stop_cloud(self):
        if self.client:
            self.client.stop()
        if self.client_task:
            self.client_task.cancel()
            await asyncio.gather(self.client_task, return_exceptions=True)
        self.client = self.client_task = None

    async def revoke(self):
        async with self.lock:
            await self.stop_cloud()
            self.clear_pending()
            self.scan = self.database = self.schema = self.mapping = self.adapter = None
            self.audit({"action": "revoke", "payload": {}}, "completed")
        return {"revoked": True, "note": "All current permissions cleared and cloud disconnected. Saved adapter remains on disk; loading it requires approval."}


def create_setup_app(store: ConfigStore, *, llm=None) -> web.Application:
    state = SetupSession(store, llm)

    @web.middleware
    async def boundary(request, handler):
        host = urlparse("http://" + request.host).hostname
        if host not in {"127.0.0.1", "localhost", "::1"}:
            raise web.HTTPForbidden(text="Local requests only.")
        origin = request.headers.get("Origin")
        if origin and origin != f"http://{request.host}":
            raise web.HTTPForbidden(text="Cross-origin requests are not allowed.")
        if request.path.startswith("/api/"):
            if not secrets.compare_digest(request.headers.get("Authorization", ""), "Bearer " + state.token):
                raise web.HTTPUnauthorized(text="Open the private setup link printed by the agent.")
        try:
            response = await handler(request)
        except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
            # Never return file contents or provider error bodies.
            message = str(exc) if isinstance(exc, ValueError) else "Could not complete this step. Check the selected path, file format and permissions."
            response = web.json_response({"error": message}, status=400)
        except Exception:
            logging.getLogger("munshi.discovery").warning("Discovery action failed")
            response = web.json_response({"error": "This step failed. No further step was approved."}, status=500)
        response.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
                                 "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    app = web.Application(middlewares=[boundary], client_max_size=256 * 1024)
    app[STATE] = state
    assets = Path(__file__).parent / "setup_static"

    async def index(request):
        return web.FileResponse(assets / "index.html")

    async def status(request):
        return web.json_response(state.state())

    async def propose(request):
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("Expected action details.")
        return web.json_response(state.propose(data.get("action"), data.get("payload", {})))

    async def decide(request):
        data = await request.json()
        if not isinstance(data, dict) or type(data.get("allow")) is not bool or not isinstance(data.get("id"), str):
            raise ValueError("Choose Allow once or Deny explicitly.")
        return web.json_response(await state.decide(data["id"], data["allow"]))

    async def revoke(request):
        return web.json_response(await state.revoke())

    async def cleanup(app):
        await state.stop_cloud()
        state.clear_pending()

    app.router.add_get("/", index)
    app.router.add_get("/api/state", status)
    app.router.add_post("/api/propose", propose)
    app.router.add_post("/api/decision", decide)
    app.router.add_post("/api/revoke", revoke)
    app.router.add_static("/assets/", assets)
    app.on_cleanup.append(cleanup)
    return app


def serve_setup(store: ConfigStore, port: int = 8765):
    app = create_setup_app(store)
    print(f"Munshi POS setup: http://127.0.0.1:{port}/#{app[STATE].token}", flush=True)
    print("Open this private link on the POS computer. Every operation requires Allow once. Ctrl+C stops the agent.", flush=True)
    web.run_app(app, host="127.0.0.1", port=port, access_log=None, print=None)
