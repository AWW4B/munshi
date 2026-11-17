"""Serve the shop's own database to the Munshi Desktop window:

    python -m munshi_agent.localdb --dir "%ProgramData%\\Munshi\\shop" [--port 0] [--allow-plaintext]

Opens (or on first use creates) the encrypted database in --dir, listens on 127.0.0.1 on a free port, and prints ONE JSON line to
standard output that the desktop shell reads: {"port": 51234, "secret": "...", "encryption": "sqlcipher", "recovery_key": null}.
`recovery_key` is non-null only on the run that created the database; the shell must show it to the owner once. Nothing else is
printed to standard output (diagnostics go to standard error), and nothing listens on any other address.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import sys

from aiohttp import web

from .api import create_local_app
from .db import ShopDatabase


async def serve(directory: str, port: int, allow_plaintext: bool) -> None:
    db, recovery = ShopDatabase.open_with_keyfile(directory, allow_plaintext=allow_plaintext)
    secret = secrets.token_urlsafe(32)
    runner = web.AppRunner(create_local_app(db, directory, secret), access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    bound = site._server.sockets[0].getsockname()[1]
    print(json.dumps({"port": bound, "secret": secret, "encryption": db.encryption, "recovery_key": recovery}), flush=True)
    try:
        # The shell owns this process: when it closes our standard input (or exits) we stop and release the database cleanly.
        await asyncio.get_running_loop().run_in_executor(None, sys.stdin.read)
    finally:
        await runner.cleanup()
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(prog="munshi_agent.localdb")
    parser.add_argument("--dir", required=True, help="folder for shop.db and keys.json")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--allow-plaintext", action="store_true", help="development only: use an unencrypted file if SQLCipher is missing")
    args = parser.parse_args()
    try:
        asyncio.run(serve(args.dir, args.port, args.allow_plaintext))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
