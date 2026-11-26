"""Run the shop server for Munshi Desktop:

    python -m munshi_cloud.hub --dir "%APPDATA%\\pk.munshi.desktop\\hub" [--lan-port 47843] [--no-lan]

Prints ONE JSON line on standard output that the desktop shell reads, for example
{"local_port": 51234, "lan_port": 47843, "secret": "...", "hub_id": "hub_...", "fingerprint": "...", "check_code": "ABCDE-FGHIJ"},
then serves until its standard input closes (the shell closes it to stop the server cleanly). Diagnostics go to standard error.
No .env file is read: the shop server is configured by the desktop app, not by files next to it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from pathlib import Path

from munshi_cloud.hub.run import start      # absolute: the installer's build runs this file as a script (scripts/build-hub.ps1)


async def serve(args) -> None:
    directory = Path(args.dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    os.chdir(directory)          # anything the service writes next to itself (development key files) stays in the hub folder
    os.environ.setdefault("MUNSHI_PRIVACY_LOG_CONTENT", "redacted")
    running = await start(directory, lan=not args.no_lan, lan_port=args.lan_port, auth_url=args.auth_url or os.environ.get("MUNSHI_AUTH_URL") or None)
    print(json.dumps(running.info()), flush=True)
    try:
        await asyncio.get_running_loop().run_in_executor(None, sys.stdin.read)
    finally:
        await running.stop()


def main() -> int:
    parser = argparse.ArgumentParser(prog="munshi_cloud.hub")
    parser.add_argument("--dir", required=True, help="the shop server's folder (database, certificates)")
    parser.add_argument("--lan-port", type=int, default=None, help="port for phones on the Wi-Fi (default 47843, kept between runs)")
    parser.add_argument("--no-lan", action="store_true", help="do not listen for phones")
    parser.add_argument("--auth-url", default="", help="the Munshi server that owns the accounts (https://...). Without it this computer keeps its own accounts: development only")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        asyncio.run(serve(args))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
