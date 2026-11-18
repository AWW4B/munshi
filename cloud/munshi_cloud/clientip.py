"""The real client address, when the cloud runs behind a reverse proxy.

In production Caddy terminates TLS and forwards to this server on 127.0.0.1, so every request arrives with
`request.remote == "127.0.0.1"`. Everything keyed on the client address then collapses into one: every login attempt
in the country shares one rate-limit bucket, the audit log records the proxy instead of the caller, and the
developer portal's address allow-list sees only the proxy.

The proxy tells us the real address in X-Forwarded-For. But that header is just text a client can send too, so it is
believed only when the request came *from* a proxy we trust:

    the direct peer (the TCP connection's own address) is in MUNSHI_TRUSTED_PROXIES  ->  use X-Forwarded-For
    anything else                                                                     ->  leave request.remote alone

MUNSHI_TRUSTED_PROXIES is a comma-separated list of addresses or networks; it defaults to the loopback addresses,
which is where Caddy connects from on the VM. A client on the internet cannot pass this check -- its peer address is
its own -- so a header it forges is ignored.

Which entry of X-Forwarded-For is the client: the first valid address. Caddy, by default, does not trust an incoming
X-Forwarded-For from the internet and writes the header itself, so the first entry is the address Caddy saw. If Caddy
is ever configured to trust another proxy in front of it (its `trusted_proxies` option), that other proxy's address
list comes first and this needs revisiting.

The corrected address is applied with request.clone(remote=...), and the clone is what every later middleware and
handler receives -- including the agent WebSocket gateway, whose upgrade works on a clone because it shares the
original request's connection.

Installed only for MUNSHI_ROLE=cloud. The shop computer's hub is never behind a proxy, and its LAN guard must judge
the real peer; trusting a header there would only widen what it has to defend.
"""

from __future__ import annotations

import ipaddress
import logging
import os

from aiohttp import web

log = logging.getLogger("munshi.clientip")

DEFAULT_TRUSTED = "127.0.0.1,::1"
Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def _normalise(text: str | None) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """An address, or None if the text is not one. An IPv4 address carried in IPv6 (::ffff:1.2.3.4) is unwrapped,
    so a dual-stack socket's view of a loopback peer still matches 127.0.0.1."""
    if not text:
        return None
    value = text.strip()
    if value.startswith("[") and "]" in value:                 # "[2001:db8::1]:443" -> "2001:db8::1"
        value = value[1:value.index("]")]
    elif value.count(":") == 1:                                 # "203.0.113.7:51234" -> "203.0.113.7"
        value = value.split(":", 1)[0]
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def trusted_networks(env=None) -> tuple[Network, ...]:
    """MUNSHI_TRUSTED_PROXIES as networks. An entry that is not an address or a network is skipped with a warning,
    so a typo narrows trust rather than widening it."""
    env = os.environ if env is None else env
    raw = env.get("MUNSHI_TRUSTED_PROXIES")
    if raw is None or not raw.strip():
        raw = DEFAULT_TRUSTED
    networks: list[Network] = []
    for entry in (part.strip() for part in raw.split(",")):
        if not entry:
            continue
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            log.warning("MUNSHI_TRUSTED_PROXIES: %r is not an address or a network; it is ignored", entry)
    return tuple(networks)


def _peer(request: web.Request) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """The address at the other end of the TCP connection itself, never anything a header says."""
    transport = request.transport
    peername = transport.get_extra_info("peername") if transport is not None else None
    if not peername:
        return None
    host = peername[0] if isinstance(peername, (tuple, list)) else peername
    return _normalise(str(host))


def forwarded_client(header: str | None) -> str | None:
    """The first valid address in an X-Forwarded-For header, or None."""
    if not header:
        return None
    for token in header.split(","):
        address = _normalise(token)
        if address is not None:
            return str(address)
    return None


def client_ip_middleware(trusted: tuple[Network, ...] | None = None):
    """The middleware. `trusted` is read from the environment when it is built, not per request."""
    networks = trusted if trusted is not None else trusted_networks()

    @web.middleware
    async def client_ip(request: web.Request, handler):
        peer = _peer(request)
        if peer is None or not any(peer in network for network in networks):
            return await handler(request)                       # not from a proxy we trust: the header means nothing
        client = forwarded_client(request.headers.get("X-Forwarded-For"))
        if client is None:
            return await handler(request)                       # trusted peer, but no usable header: keep the peer
        return await handler(request.clone(remote=client))

    return client_ip


__all__ = ["DEFAULT_TRUSTED", "client_ip_middleware", "forwarded_client", "trusted_networks"]
