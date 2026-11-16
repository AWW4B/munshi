"""Command line: enroll, run, status, and Windows service management.

    python -m munshi_agent enroll --cloud https://cloud.example --code ABCD-1234 --db C:\\NexoPOS\\database\\database.sqlite
    python -m munshi_agent run
    python -m munshi_agent service install|start|stop|remove
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib import request
from urllib.error import HTTPError

from . import __version__
from .client import RESTART_EXIT_CODE, AgentClient, FatalAuthError, RestartRequested
from .config import AgentConfig, ConfigStore


def setup_logging(home: Path) -> None:
    (home / "logs").mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    file_handler = RotatingFileHandler(home / "logs" / "agent.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
    file_handler.setFormatter(fmt)
    stream = logging.StreamHandler()
    stream.setFormatter(fmt)
    logging.basicConfig(level=logging.INFO, handlers=[file_handler, stream])


def enroll(store: ConfigStore, cloud: str, code: str, db_path: str, adapter_path: str | None = None) -> None:
    cloud = cloud.rstrip("/")
    if not Path(db_path).is_file():
        sys.exit(f"Database not found: {db_path}")
    if adapter_path:
        from .adapters import load_adapter
        adapter = load_adapter(adapter_path)
        if Path(adapter["database"]["path"]).resolve() != Path(db_path).resolve():
            sys.exit("The approved adapter belongs to another database.")
    body = json.dumps({"code": code, "agent_version": __version__}).encode()
    req = request.Request(cloud + "/api/agent/enroll", data=body, headers={"Content-Type": "application/json"})
    try:
        with request.urlopen(req, timeout=30) as response:
            data = json.load(response)
    except HTTPError as exc:
        sys.exit(f"Enrollment failed: {exc.code} {exc.read().decode(errors='replace')}")
    store.save(AgentConfig(cloud_url=cloud, agent_id=data["agent_id"], db_path=str(Path(db_path).resolve()), adapter_path=adapter_path))
    store.save_token(data["token"])
    print(f"Enrolled as agent {data['agent_id']} for shop {data['shop_name']}.")


def run(store: ConfigStore) -> int:
    client = AgentClient(store)
    try:
        asyncio.run(client.run_forever())
    except RestartRequested:
        return RESTART_EXIT_CODE
    except FatalAuthError as exc:
        logging.getLogger("munshi.agent").error("stopping: %s", exc)
        return 3
    except KeyboardInterrupt:
        pass
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="munshi-agent")
    sub = parser.add_subparsers(dest="command", required=True)
    p_enroll = sub.add_parser("enroll", help="Register this shop PC with the Munshi cloud")
    p_enroll.add_argument("--cloud", required=True)
    p_enroll.add_argument("--code", required=True)
    p_enroll.add_argument("--db", required=True, help="Path to the NexoPOS SQLite database")
    p_enroll.add_argument("--adapter", help="Path to a reviewed discovery adapter")
    p_discover = sub.add_parser("discover", help="Open local POS setup with approval before every step")
    p_discover.add_argument("--port", type=int, default=8765)
    p_discover.add_argument("--home", type=Path, help="Local folder for this agent's adapter and enrollment")
    p_discover.add_argument("--env-file", help="Explicit .env file containing mapping AI configuration")
    sub.add_parser("run", help="Run in the foreground")
    sub.add_parser("status", help="Show configuration")
    p_service = sub.add_parser("service", help="Manage the Windows service")
    p_service.add_argument("action", choices=["install", "start", "stop", "remove"])
    args = parser.parse_args(argv)

    store = ConfigStore()
    if args.command == "discover":
        from .local_setup import serve_setup
        from .mapping_llm import load_env
        if not 1 <= args.port <= 65535:
            parser.error("port must be between 1 and 65535")
        if args.env_file:
            load_env(args.env_file)
        serve_setup(ConfigStore(args.home.resolve()) if args.home else store, args.port)
        return 0
    if args.command == "enroll":
        enroll(store, args.cloud, args.code, args.db, args.adapter)
        return 0
    if args.command == "status":
        config = store.load()
        print(json.dumps({"version": __version__, "agent_id": config.agent_id, "cloud": config.cloud_url, "db": config.db_path, "home": str(store.home)}, indent=2))
        return 0
    if args.command == "service":
        from . import service

        return service.manage(args.action)
    setup_logging(store.home)
    return run(store)


if __name__ == "__main__":
    sys.exit(main())
