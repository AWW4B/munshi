"""The real client address behind Caddy, and only from Caddy.

Behind the reverse proxy every connection arrives from 127.0.0.1, so without this every caller in the country shares
one rate-limit bucket and the audit log records the proxy. X-Forwarded-For fixes that -- but only if it is believed
from the proxy and from nobody else, because any client can send that header.
"""

from __future__ import annotations

import logging
from unittest.mock import Mock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer, make_mocked_request

from munshi_cloud.app import Settings, create_app
from munshi_cloud.clientip import client_ip_middleware, forwarded_client, trusted_networks

LOOPBACK = trusted_networks({"MUNSHI_TRUSTED_PROXIES": "127.0.0.1,::1"})


def request_from(peer, headers=None):
    """A request whose TCP peer is `peer` -- what the connection says, which no header can change."""
    transport = Mock()
    transport.get_extra_info = lambda name, default=None: (peer, 51234) if name == "peername" and peer else default
    return make_mocked_request("GET", "/", headers=headers or {}, transport=transport)


async def seen_remote(request, trusted=LOOPBACK):
    """What a handler behind the middleware sees as request.remote."""
    async def handler(req):
        return req.remote

    return await client_ip_middleware(trusted)(request, handler)


# ---------------------------------------------------------------------------- the rules, one at a time
async def test_a_spoofed_header_from_an_untrusted_peer_is_ignored():
    """A client on the internet sending its own X-Forwarded-For must not be able to choose its address."""
    request = request_from("203.0.113.9", {"X-Forwarded-For": "198.51.100.1"})
    assert await seen_remote(request) == request.remote
    assert await seen_remote(request) != "198.51.100.1"


async def test_the_header_from_the_proxy_on_loopback_is_honoured():
    assert await seen_remote(request_from("127.0.0.1", {"X-Forwarded-For": "198.51.100.1"})) == "198.51.100.1"


async def test_ipv6_loopback_is_trusted_too():
    assert await seen_remote(request_from("::1", {"X-Forwarded-For": "198.51.100.1"})) == "198.51.100.1"


async def test_a_loopback_peer_seen_through_a_dual_stack_socket_is_still_loopback():
    assert await seen_remote(request_from("::ffff:127.0.0.1", {"X-Forwarded-For": "198.51.100.1"})) == "198.51.100.1"


@pytest.mark.parametrize("garbage", ["", "   ", "not-an-ip", "unknown", "999.1.1.1", ",,,", "<script>"])
async def test_a_garbage_header_falls_back_to_the_peer(garbage):
    request = request_from("127.0.0.1", {"X-Forwarded-For": garbage})
    assert await seen_remote(request) == request.remote


async def test_a_missing_header_leaves_the_peer():
    request = request_from("127.0.0.1")
    assert await seen_remote(request) == request.remote


async def test_the_first_valid_address_in_the_list_is_the_client():
    assert await seen_remote(request_from("127.0.0.1", {"X-Forwarded-For": "junk, 198.51.100.7, 10.0.0.2"})) == "198.51.100.7"


async def test_a_request_with_no_peer_at_all_is_left_alone():
    request = request_from(None, {"X-Forwarded-For": "198.51.100.1"})
    assert await seen_remote(request) == request.remote


@pytest.mark.parametrize("header,expected", [
    ("198.51.100.1", "198.51.100.1"),
    ("198.51.100.1:5555", "198.51.100.1"),
    ("[2001:db8::1]:443", "2001:db8::1"),
    ("2001:db8::1", "2001:db8::1"),
    ("::ffff:198.51.100.1", "198.51.100.1"),
])
def test_addresses_are_read_in_the_forms_proxies_write_them(header, expected):
    assert forwarded_client(header) == expected


# ---------------------------------------------------------------------------- configuration
def test_the_default_trusts_only_loopback():
    networks = trusted_networks({})
    assert {str(n) for n in networks} == {"127.0.0.1/32", "::1/128"}


def test_a_typo_in_the_trusted_list_narrows_trust_rather_than_widening_it(caplog):
    with caplog.at_level(logging.WARNING, logger="munshi.clientip"):
        networks = trusted_networks({"MUNSHI_TRUSTED_PROXIES": "127.0.0.1, not-an-address"})
    assert {str(n) for n in networks} == {"127.0.0.1/32"}
    assert "not-an-address" in caplog.text


def test_a_network_can_be_trusted():
    networks = trusted_networks({"MUNSHI_TRUSTED_PROXIES": "10.0.0.0/8"})
    assert any(__import__("ipaddress").ip_address("10.4.5.6") in n for n in networks)


def test_the_middleware_runs_first_in_the_cloud_and_not_at_all_in_the_hub(tmp_path):
    cloud = create_app(Settings(db_path=str(tmp_path / "c.sqlite"), role="cloud"))
    hub = create_app(Settings(db_path=str(tmp_path / "h.sqlite"), role="hub"))
    assert cloud.middlewares[0].__name__ == "client_ip"
    assert all(getattr(m, "__name__", "") != "client_ip" for m in hub.middlewares)


# ---------------------------------------------------------------------------- end to end, through the real app
@pytest.fixture
async def cloud_client(tmp_path):
    """The cloud app over a real socket. The test client connects from 127.0.0.1, i.e. it stands where Caddy does."""
    app = create_app(Settings(db_path=str(tmp_path / "cloud.sqlite"), role="cloud"))
    client = TestClient(TestServer(app))
    await client.start_server()
    yield client
    await client.close()


async def wrong_login(client, ip):
    response = await client.post("/api/auth/login", json={"username": "nobody", "password": "wrong-password"},
                                 headers={"X-Forwarded-For": ip})
    return response.status


async def test_different_client_ips_get_separate_rate_limit_buckets(cloud_client):
    """Ten failed logins from one address lock that address out -- and only that address."""
    for _ in range(10):
        assert await wrong_login(cloud_client, "198.51.100.1") == 401
    assert await wrong_login(cloud_client, "198.51.100.1") == 429, "the first address should now be rate-limited"
    assert await wrong_login(cloud_client, "198.51.100.2") == 401, "a different client must not share its bucket"


async def test_behind_an_untrusted_peer_the_header_cannot_buy_a_fresh_bucket(tmp_path, monkeypatch):
    """The other side of the same coin: if the peer is not a trusted proxy, rotating X-Forwarded-For must not let a
    client dodge the limit. Here loopback is deliberately NOT trusted, so every request is the same caller."""
    monkeypatch.setenv("MUNSHI_TRUSTED_PROXIES", "10.9.9.9")
    app = create_app(Settings(db_path=str(tmp_path / "cloud.sqlite"), role="cloud"))
    async with TestClient(TestServer(app)) as client:
        statuses = [await wrong_login(client, f"198.51.100.{n}") for n in range(1, 12)]
    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429, "a forged header from an untrusted peer bought a fresh bucket"


async def test_enrollment_attempts_are_limited_per_real_client(cloud_client):
    """The agent enrollment endpoint limits attempts by client address. Behind Caddy that must be the caller's, not the
    proxy's, or one person's typos would lock out every shop in the country."""
    async def attempt(ip):
        response = await cloud_client.post("/api/agent/enroll", json={"code": "WRONG-CODE", "agent_version": "2.0.0"},
                                           headers={"X-Forwarded-For": ip})
        return response.status

    for _ in range(5):
        assert await attempt("198.51.100.10") == 401
    assert await attempt("198.51.100.10") == 429, "the sixth try from one address should be refused"
    assert await attempt("198.51.100.11") == 401, "a different client must have its own bucket"


async def test_every_handler_reads_the_real_client(tmp_path):
    """Anything that reads request.remote -- rate limits, audit rows, the portal's allow-list -- gets the client's
    address, and a request with no header still gets the peer's."""
    seen = []

    async def probe(request):
        seen.append(request.remote)
        return web.json_response({})

    app = create_app(Settings(db_path=str(tmp_path / "cloud.sqlite"), role="cloud"))
    app.router.add_get("/__probe__", probe)
    async with TestClient(TestServer(app)) as client:
        await client.get("/__probe__", headers={"X-Forwarded-For": "198.51.100.77"})
        await client.get("/__probe__")
    assert seen == ["198.51.100.77", "127.0.0.1"]
