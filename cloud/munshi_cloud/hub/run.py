"""Start and stop the shop server (used by `python -m munshi_cloud.hub` and by the tests, which run the real listeners)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path

from aiohttp import web

from ..aiconfig import for_shop_computer, load_ai_config
from .. import cloudauth
from ..app import Settings, create_app
from .relay_client import RelayClient
from .reporter import install_reporter
from .server import DISCOVERY_PORT, Discovery, HubState, install
from .tls import check_code

log = logging.getLogger("munshi.hub")


@dataclass
class RunningHub:
    app: web.Application
    runner: web.AppRunner
    state: HubState
    local_port: int
    discovery: object | None = None
    relay: RelayClient | None = None

    def info(self) -> dict:
        fp = self.state.tls.server_fingerprint()
        return {"local_port": self.local_port, "lan_port": self.state.lan_port if self.state.lan_listening else None, "lan_error": self.state.lan_error,
                "secret": self.state.secret, "hub_id": self.state.hub_id, "fingerprint": fp, "check_code": check_code(fp)}

    async def stop(self) -> None:
        if self.relay is not None:
            await self.relay.stop()
        if self.discovery is not None:
            self.discovery.close()
        await self.runner.cleanup()


async def start(directory: str | Path, *, lan: bool = True, lan_host: str = "0.0.0.0", lan_port: int | None = None, discovery: bool = True,
                app_factory=None, auth_url: str | None = None) -> RunningHub:
    directory = Path(directory).resolve()
    state = HubState.load(directory)
    settings = Settings(db_path=str(directory / "munshi.sqlite"), engine="sqlite")
    app = app_factory(settings) if app_factory else create_app(settings, ai_config=for_shop_computer(load_ai_config()))
    if auth_url:        # accounts live on the Munshi server: this computer signs people in through it and never keeps a password
        cloudauth.install(app, auth_url)
    install(app, state)
    install_reporter(app)       # each finished assistant request is also reported to the Munshi server for staff
    relay = RelayClient(directory, state)
    app.middlewares.insert(0, relay.no_pairing_over_relay)      # before the guard: relayed phones may not pair
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    local = web.TCPSite(runner, "127.0.0.1", 0)
    await local.start()
    local_port = local._server.sockets[0].getsockname()[1]
    if lan:
        wanted = lan_port if lan_port is not None else state.lan_port
        # The usual port first (a firewall rule can name it), then a few neighbours; the phone finds a new port by discovery.
        for port in [wanted] + ([wanted + i for i in range(1, 6)] if wanted else []) + [0]:
            try:
                site = web.TCPSite(runner, lan_host, port, ssl_context=state.tls.server_context())
                await site.start()
            except OSError as exc:
                state.lan_error = f"Port {port} is in use ({exc.strerror or exc})."
                continue
            bound = site._server.sockets[0].getsockname()[1]
            if bound != state.lan_port:
                state.remember_port(bound)
            state.lan_listening, state.lan_error = True, ""
            break
    else:
        state.lan_error = "Phones are turned off on this computer."
    running = RunningHub(app=app, runner=runner, state=state, local_port=local_port)
    if state.lan_listening:
        running.relay = relay
        await relay.start()
    if lan and discovery and state.lan_listening:
        try:
            transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(lambda: Discovery(state), local_addr=(lan_host, DISCOVERY_PORT))
            running.discovery = transport
        except OSError as exc:      # not fatal: phones then rely on the addresses they already know, or a new QR scan
            log.warning("discovery is not available: %s", exc)
    return running
