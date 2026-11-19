"""Quick login: a signed-in computer makes a code, a phone redeems it. Every code is different, works once and expires."""

import asyncio
import time

import pytest
from conftest import FakeLLM
from harness import make_env  # noqa: F401  (fixture)
from munshi_cloud import quicklogin
from munshi_cloud.api import LIMITER, STORE, TENANT_ROLES
from munshi_cloud.security import hash_token

START, CLAIM = "/api/auth/link/start", "/api/auth/link/claim"


@pytest.fixture
async def desk(make_env):
    env = await make_env(FakeLLM())
    store = env.app[STORE]
    env.tokens = {"owner": env.token}
    for role in TENANT_ROLES:
        if role != "owner":
            store.create_user(env.tenant["id"], f"{role}-q", env.hashed, role)
            env.tokens[role] = await env.login(f"{role}-q")
    store.create_user(None, "ops-q", env.hashed, "staff")
    store.create_user(None, "boss-q", env.hashed, "admin")
    env.tokens["staff"], env.tokens["admin"] = await env.login("ops-q"), await env.login("boss-q")
    return env


async def make_code(desk, role="owner"):
    status, body = await desk.call("POST", START, {}, token=desk.tokens[role])
    assert status == 200, body
    return body["code"]


async def test_the_phone_is_signed_in_as_the_same_account(desk):
    code = await make_code(desk)
    status, body = await desk.call("POST", CLAIM, {"code": code}, token="")
    assert status == 200 and body["user"] == {"username": "owner1", "role": "owner"}
    status, me = await desk.call("GET", "/api/me", token=body["token"])
    assert status == 200 and me["username"] == "owner1"


async def test_every_code_is_different_across_users_computers_and_repeats(desk):
    codes = []
    for role in TENANT_ROLES:
        codes += [await make_code(desk, role) for _ in range(5)]
    assert len(codes) == 20 and len(set(codes)) == 20
    assert all(len(c) >= 43 for c in codes)                                                   # 32 random bytes, URL-safe
    assert len({hash_token(c) for c in codes}) == 20


async def test_a_code_works_once_and_a_second_phone_is_refused(desk):
    code = await make_code(desk)
    assert (await desk.call("POST", CLAIM, {"code": code}, token=""))[0] == 200
    status, body = await desk.call("POST", CLAIM, {"code": code}, token="")
    assert status == 401 and body["error"] == quicklogin.UNUSABLE


async def test_two_phones_scanning_at_the_same_moment_cannot_both_get_in(desk):
    code = await make_code(desk)
    results = await asyncio.gather(*[desk.call("POST", CLAIM, {"code": code}, token="") for _ in range(6)])
    assert sorted(status for status, _ in results) == [200, 401, 401, 401, 401, 401]


async def test_a_code_expires_after_five_minutes(desk):
    code = await make_code(desk)
    store = desk.app[STORE]
    with store._tx() as c:
        changed = c.execute("UPDATE login_links SET expires_at = ? WHERE code_hash = ?", (time.time() - 1, hash_token(code))).rowcount
    assert changed == 1
    assert (await desk.call("POST", CLAIM, {"code": code}, token=""))[0] == 401
    fresh = await make_code(desk)
    row = store._one("SELECT created_at, expires_at FROM login_links WHERE code_hash = ?", (hash_token(fresh),))
    assert round(row["expires_at"] - row["created_at"]) == quicklogin.CODE_TTL_S == 300


async def test_asking_for_a_new_code_cancels_the_users_earlier_unused_one(desk):
    first = await make_code(desk)
    second = await make_code(desk)
    assert (await desk.call("POST", CLAIM, {"code": first}, token=""))[0] == 401
    assert (await desk.call("POST", CLAIM, {"code": second}, token=""))[0] == 200


async def test_one_users_new_code_does_not_cancel_another_users_code(desk):
    owner, viewer = await make_code(desk, "owner"), await make_code(desk, "viewer")
    await make_code(desk, "salesman")
    assert (await desk.call("POST", CLAIM, {"code": owner}, token=""))[0] == 200
    assert (await desk.call("POST", CLAIM, {"code": viewer}, token=""))[0] == 200


async def test_only_the_hash_is_stored_never_the_code(desk):
    code = await make_code(desk)
    rows = desk.app[STORE]._all("SELECT * FROM login_links")
    assert len(rows) == 1 and rows[0]["code_hash"] == hash_token(code)
    assert code not in str(rows)


@pytest.mark.parametrize("bad", ["", "   ", "x", "A" * 200, "../../etc/passwd", "x' OR 1=1 --", None, 12345, {"a": 1}])
async def test_a_wrong_or_malformed_code_looks_exactly_like_an_expired_one(desk, bad):
    status, body = await desk.call("POST", CLAIM, {"code": bad}, token="")
    assert status == 401 and body["error"] == quicklogin.UNUSABLE


async def test_starting_needs_a_signed_in_shop_user_and_never_works_for_operators(desk):
    assert (await desk.call("POST", START, {}, token=""))[0] == 401
    for role in ("staff", "admin"):
        assert (await desk.call("POST", START, {}, token=desk.tokens[role]))[0] == 403, role
    for role in TENANT_ROLES:
        assert (await desk.call("POST", START, {}, token=desk.tokens[role]))[0] == 200, role


async def test_a_code_stops_working_if_the_user_or_the_shop_is_switched_off_meanwhile(desk):
    store = desk.app[STORE]
    code = await make_code(desk, "viewer")
    user = store.user_by_username("viewer-q")
    with store._tx() as c:
        c.execute("UPDATE users SET active = 0 WHERE id = ?", (user["id"],))
    assert (await desk.call("POST", CLAIM, {"code": code}, token=""))[0] == 401
    code = await make_code(desk, "owner")
    store.set_tenant_status(desk.tenant["id"], "suspended")
    assert (await desk.call("POST", CLAIM, {"code": code}, token=""))[0] == 401


async def test_an_operators_row_in_the_table_still_cannot_be_redeemed(desk):
    store = desk.app[STORE]
    staff = store.user_by_username("ops-q")
    code = quicklogin.new_code()
    with store._tx() as c:
        c.execute("INSERT INTO login_links (code_hash, user_id, created_at, expires_at, used_at) VALUES (?,?,?,?,NULL)",
                  (hash_token(code), staff["id"], time.time(), time.time() + 300))
    assert (await desk.call("POST", CLAIM, {"code": code}, token=""))[0] == 401


async def test_redeeming_is_rate_limited_per_address(desk):
    for _ in range(10):
        await desk.app[LIMITER].allow("link-claim:127.0.0.1", 10, 60)
    status, _ = await desk.call("POST", CLAIM, {"code": "anything"}, token="")
    assert status == 429


async def test_creating_and_using_a_code_are_both_in_the_audit_log(desk):
    code = await make_code(desk)
    await desk.call("POST", CLAIM, {"code": code}, token="")
    entries = desk.app[STORE].audit_entries(50)
    actions = [e["action"] for e in entries]
    assert "login_link.create" in actions and "login_link.claim" in actions
    assert code not in str(entries)


def test_expired_codes_are_deleted_a_day_after_they_stop_working(tmp_path):
    from munshi_cloud.store import Store

    store = Store(str(tmp_path / "s.sqlite"))
    store.extend(quicklogin.SCHEMA)
    tenant = store.create_tenant("T", "pilot", quota=5)
    user = store.create_user(tenant["id"], "u1", "x", "owner")
    now = time.time()
    with store._tx() as c:
        for name, expires in (("old", now - 3 * 86400), ("recent", now - 3600), ("live", now + 300)):
            c.execute("INSERT INTO login_links (code_hash, user_id, created_at, expires_at, used_at) VALUES (?,?,?,?,NULL)", (name, user["id"], now, expires))
    assert quicklogin.purge_expired(store, now) == 1
    assert {r["code_hash"] for r in store._all("SELECT code_hash FROM login_links")} == {"recent", "live"}
