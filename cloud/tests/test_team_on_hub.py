"""A team member invited on a shop computer is created on the Munshi server (it holds every password) and shadowed on the computer."""

import pytest
from munshi_cloud import cloudauth
from munshi_cloud.hub.pos import LINK
from munshi_cloud.security import verify_password
from test_cloudauth import PASSWORD, World


@pytest.fixture
async def world(tmp_path):
    w = await World().setup(tmp_path)
    yield w
    await w.close()


async def _owner(world):
    status, body = await world.hub_call("POST", "/api/auth/signup", {"username": "hubowner", "password": PASSWORD, "shop_name": "Hub Shop", "phone": "03001234567"})
    assert status == 201, body
    return body["token"]


async def _invite(world, token, role="Salesman"):
    status, body = await world.hub_call("POST", "/api/team/invite", {"role": role, "phone": "03001234567"}, token=token)
    assert status == 200 and body["code"], body
    return body["code"]


async def test_a_member_joined_on_the_shop_computer_can_sign_in_there(world):
    owner = await _owner(world)
    assert world.hub.app[LINK].linked                                               # the owner's sign-in linked the computer
    code = await _invite(world, owner)
    status, body = await world.hub_call("POST", "/api/team/join", {"code": code, "username": "sales1", "password": PASSWORD, "name": "Sami"})
    assert status == 201, body
    on_cloud, on_hub = world.cloud_store.user_by_username("sales1"), world.hub_store.user_by_username("sales1")
    assert verify_password(PASSWORD, on_cloud["password_hash"]) and on_cloud["role"] == "salesman"
    assert on_hub["id"] == on_cloud["id"] and on_hub["password_hash"] == cloudauth.NOT_A_PASSWORD and on_hub["role"] == "salesman"
    assert on_cloud["tenant_id"] == world.hub_store.user_by_username("hubowner")["tenant_id"]
    status, body = await world.hub_call("POST", "/api/auth/login", {"username": "sales1", "password": PASSWORD})
    assert status == 200 and body["user"] == {"username": "sales1", "role": "salesman"}
    team = (await world.hub_call("GET", "/api/team", token=owner))[1]
    assert any(m["name"] == "Sami" and m["role"] == "Salesman" for m in team["items"])
    assert (await world.hub_call("POST", "/api/team/join", {"code": code, "username": "sales2", "password": PASSWORD}))[0] == 401   # the code was used


async def test_taken_username_and_unlinked_computer(world):
    owner = await _owner(world)
    world.cloud_store.create_user(world.hub_store.user_by_username("hubowner")["tenant_id"], "taken-name", "x", "viewer")
    code = await _invite(world, owner)
    status, body = await world.hub_call("POST", "/api/team/join", {"code": code, "username": "taken-name", "password": PASSWORD})
    assert status == 409 and "taken" in body["error"]
    world.hub.app[LINK].data = {}                                                    # not linked
    status, body = await world.hub_call("POST", "/api/team/join", {"code": code, "username": "fresh-name", "password": PASSWORD})
    assert status == 503 and "not linked" in body["error"]
    assert world.hub_store.user_by_username("fresh-name") is None


async def test_the_server_route_needs_the_agent_and_refuses_owner_roles(world):
    await _owner(world)
    data = world.hub.app[LINK].data
    headers = {"Authorization": f"Bearer {data['token']}", "X-Munshi-Agent": data["agent_id"]}
    url = world.cloud_url + "/api/agent/team/member"
    body = {"username": "someone", "password": PASSWORD, "role": "owner"}
    async with world.http.post(url, json=body) as r:
        assert r.status == 401
    for role in ("owner", "staff", "admin"):
        async with world.http.post(url, json={**body, "role": role}, headers=headers) as r:
            assert r.status == 400, role
    assert world.cloud_store.user_by_username("someone") is None
    async with world.http.post(url, json={**body, "role": "viewer"}, headers=headers) as r:
        assert r.status == 201 and (await r.json())["role"] == "viewer"
