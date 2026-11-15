import json
import time

import aiohttp
import pytest
from conftest import FakeLLM
from harness import make_env  # noqa: F401  (fixture)
from munshi_cloud import prompts
from munshi_cloud.api import STORE
from munshi_cloud.llm import LLMRejected, LLMUnavailable
from munshi_cloud.shopdata import UnreadableImport, parse_import
from test_shopapi import agent

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
LEDGER = ("Date,Party Name,Item,Amount\n05/11/2026,Rehman Medicos,Panadol 500mg,24000\n06/11/2026,Noor Hall,ORS sachets,50400\n07/11/2026,Rehman Medicos,Brufen 400,18000\n").encode()


def upload(name, content, field="file"):
    form = aiohttp.FormData()
    form.add_field(field, content, filename=name, content_type="application/octet-stream")
    return form


async def post_file(env, path, name, content, token=None, field="file"):
    async with env.http.post(env.url + path, data=upload(name, content, field), headers={"Authorization": f"Bearer {token or env.token}"}) as r:
        return r.status, await r.json()


@pytest.fixture
async def desk(make_env):
    env = await make_env(FakeLLM(), results=agent)
    env.add_user("salesman1", "salesman"), env.add_user("viewer1", "viewer")
    env.tokens = {"salesman": await env.login("salesman1"), "viewer": await env.login("viewer1")}
    return env


# ------------------------------------------------------------------ the parser


def test_parser_matches_headers_in_english_and_urdu_and_reports_the_shapes_the_screen_reads():
    parsed = parse_import("a.csv", LEDGER)
    assert parsed["found"] == {"customers": 2, "products": 3, "sales": 3} and parsed["issues"] == []
    assert parsed["mapping"] == [{"source": "date", "target": "Date", "sample": "05/11/2026", "confidence": "high"},
                                 {"source": "party name", "target": "Customer", "sample": "Rehman Medicos", "confidence": "high"},
                                 {"source": "item", "target": "Product", "sample": "Panadol 500mg", "confidence": "high"},
                                 {"source": "amount", "target": "Amount", "sample": "24000", "confidence": "high"}]
    urdu = parse_import("a.csv", "تاریخ,نام,رقم\n2026-11-05,بلال,5000\n".encode("utf-8"))
    assert urdu["rows"][0]["party"] == "بلال" and urdu["rows"][0]["amount"] == 5000.0


def test_dates_are_read_day_first():
    parsed = parse_import("a.csv", b"Date,Party,Amount\n05/11/2026,A,100\n13-11-2026,B,100\n2026-11-14,C,100\n")
    stamps = [time.strftime("%Y-%m-%d", time.localtime(r["ts"])) for r in parsed["rows"]]
    assert stamps == ["2026-11-05", "2026-11-13", "2026-11-14"]


def test_debit_and_credit_columns_decide_the_kind():
    parsed = parse_import("a.csv", b"Party,Debit,Credit\nA,5000,\nB,,3000\nC,0,0\n")
    assert [(r["kind"], r["amount"], r["on_credit"]) for r in parsed["rows"]] == [("sale", 5000.0, True), ("payment_received", 3000.0, False)]
    assert parsed["issues"][0]["count"] == 1 and "no amount" in parsed["issues"][0]["text"]               # the 0/0 row is skipped, and the owner is told


def test_thousands_separators_currency_words_bom_and_semicolons():
    data = "﻿Party;Amount\nA;Rs 1,250.50\nB;PKR 2,000\n".encode("utf-8")
    assert [r["amount"] for r in parse_import("a.csv", data)["rows"]] == [1250.5, 2000.0]


def test_problems_are_reported_not_hidden():
    future = time.strftime("%d/%m/%Y", time.localtime(time.time() + 30 * 86400))
    parsed = parse_import("a.csv", f"Date,Party,Amount\n05/11/2026,Rehman,100\n05/11/2026,Rehman,100\n{future},A,50\nsoon-ish,B,60\n07/11/2026,C,lots\n07/11/2026,D,-5\n".encode())
    kinds = {i["id"]: i for i in parsed["issues"]}
    assert set(kinds) == {"dup", "future", "date", "amount", "empty"} and kinds["dup"]["kind"] == "Possible duplicates" and "Rehman" in kinds["dup"]["text"]
    assert kinds["future"]["count"] == 1 and kinds["date"]["count"] == 1 and kinds["amount"]["text"].startswith("An amount is not a number in row 6") and kinds["empty"]["count"] == 1
    assert all(set(i) == {"id", "kind", "text", "count"} for i in parsed["issues"]) and len(parsed["rows"]) == 4


@pytest.mark.parametrize("name, content, fragment", [("a.csv", b"Party,Notes\nA,x\n", "No amount column"), ("a.csv", b"", "No amount column"), ("a.csv", b"Party,Amount\n", "no rows"),
                                                     ("a.csv", b"Party,Amount\nA,abc\n", "no rows"), ("a.pdf", b"%PDF", "Only CSV")])
def test_unusable_files_are_refused_with_a_reason(name, content, fragment):
    with pytest.raises(UnreadableImport, match=fragment):
        parse_import(name, content)


def test_row_limit_is_enforced():
    big = "Party,Amount\n" + "".join(f"P{i},{i + 1}\n" for i in range(6000))
    assert len(parse_import("a.csv", big.encode())["rows"]) == 5000


# ------------------------------------------------------------------ the endpoints


async def test_preview_then_commit_creates_dated_confirmed_entries(desk):
    status, out = await post_file(desk, "/api/import/preview", "stock-book.csv", LEDGER)
    assert status == 200 and set(out) == {"id", "file", "found", "mapping", "issues"} and out["file"] == "stock-book.csv" and out["found"]["sales"] == 3
    assert desk.app[STORE]._one("SELECT COUNT(*) AS n FROM entries")["n"] == 0                       # staged only: nothing saved yet
    status, done = await desk.call("POST", "/api/import/commit", {})
    assert status == 200 and done == {"ok": True, "created": 3}
    items = (await desk.call("GET", "/api/entries?kind=sales"))[1]["items"]
    imported = [i for i in items if i["via"] == "import"]
    assert sorted(i["date"] for i in imported) == ["2026-11-05", "2026-11-06", "2026-11-07"] and {i["party"] for i in imported} == {"Rehman Medicos", "Noor Hall"}
    assert desk.app[STORE]._one("SELECT detail FROM audit_log WHERE action = 'import.commit'")["detail"].count("stock-book.csv")
    assert (await desk.call("POST", "/api/import/commit", {}))[0] == 404                              # it cannot be committed twice


async def test_future_dates_are_saved_as_today(desk):
    future = time.strftime("%d/%m/%Y", time.localtime(time.time() + 40 * 86400))
    await post_file(desk, "/api/import/preview", "a.csv", f"Date,Party,Amount\n{future},A,500\n".encode())
    await desk.call("POST", "/api/import/commit", {})
    saved = desk.app[STORE]._one("SELECT confirmed_at FROM entries")["confirmed_at"]
    assert abs(saved - time.time()) < 60


async def test_a_new_preview_replaces_the_one_before_and_commit_can_target_an_id(desk):
    _, first = await post_file(desk, "/api/import/preview", "a.csv", b"Party,Amount\nA,100\n")
    _, second = await post_file(desk, "/api/import/preview", "b.csv", b"Party,Amount\nB,200\nC,300\n")
    assert (await desk.call("POST", "/api/import/commit", {"id": first["id"]}))[0] == 404             # the first was replaced
    assert (await desk.call("POST", "/api/import/commit", {"id": second["id"]}))[1]["created"] == 2


@pytest.mark.parametrize("name, content, status", [("book.xlsx", b"PK\x03\x04", 415), ("book.xls", b"x", 415), ("a.csv", b"Party,Notes\nA,x\n", 422), ("a.pdf", b"%PDF-1.4", 422)])
async def test_preview_refuses_unusable_files(desk, name, content, status):
    code, out = await post_file(desk, "/api/import/preview", name, content)
    assert code == status and out["error"]
    if name.endswith(("xlsx", "xls")):
        assert "Save As, CSV" in out["error"]


async def test_upload_limits_and_malformed_requests(desk):
    big = b"Party,Amount\n" + b"A,1\n" * (1_400_000)
    assert (await post_file(desk, "/api/import/preview", "big.csv", big))[0] == 413
    async with desk.http.post(desk.url + "/api/import/preview", json={"x": 1}, headers={"Authorization": f"Bearer {desk.token}"}) as r:
        assert r.status == 400
    assert (await post_file(desk, "/api/import/preview", "a.csv", b"Party,Amount\nA,1\n", field="other"))[0] == 400


async def test_roles_and_tenant_isolation(desk):
    assert (await post_file(desk, "/api/import/preview", "a.csv", LEDGER, token=desk.tokens["viewer"]))[0] == 403
    assert (await post_file(desk, "/api/import/preview", "a.csv", LEDGER, token=desk.tokens["salesman"]))[0] == 200
    _, other = await desk.other_tenant()
    assert (await desk.call("POST", "/api/import/commit", {}, token=other))[0] == 404                 # someone else's staged file is not reachable
    assert (await desk.call("POST", "/api/import/commit", {}, token=desk.tokens["viewer"]))[0] == 403


async def test_pos_discovery_permission_is_explicit_owner_consent(desk):
    status, out = await desk.call("GET", "/api/pos-discovery/permission", token=desk.tokens["viewer"])
    assert status == 200 and out["allowed"] is False and out["scope"] == "schema_only"
    assert out["granted_at"] is None and out["revoked_at"] is None

    assert (await desk.call("POST", "/api/pos-discovery/permission", {"allow": True}, token=desk.tokens["viewer"]))[0] == 403

    status, granted = await desk.call("POST", "/api/pos-discovery/permission", {"allow": True, "note": "customer clicked allow"})
    assert status == 200 and granted["ok"] is True and granted["allowed"] is True and granted["granted_at"] and granted["revoked_at"] is None
    assert (await desk.call("GET", "/api/pos-discovery/permission", token=desk.tokens["salesman"]))[1]["allowed"] is True

    status, revoked = await desk.call("POST", "/api/pos-discovery/permission", {"allow": False})
    assert status == 200 and revoked["allowed"] is False and revoked["revoked_at"]

    actions = [r["action"] for r in desk.app[STORE]._all("SELECT action FROM audit_log ORDER BY id")]
    assert "pos_discovery.grant" in actions and "pos_discovery.revoke" in actions


# ------------------------------------------------------------------ scanning a photo


def page(*rows, title="Khata page, 8 November"):
    return {"page": title, "rows": [{"party": p, "detail": d, "amount": a, "kind": k, "on_credit": c, "confidence": conf} for p, d, a, k, c, conf in rows]}


GOOD = page(("Rehman Medicos", "Panadol 500mg x 20 carton", 24000, "sale", True, 0.94), ("Noor Medical Hall", "ORS x 6 carton", 50400, "sale", True, 0.88),
            ("Madina Clinic", "Payment received, cash", 12000, "payment_received", False, 0.71))


async def scanning(make_env, reply, **kw):
    llm = FakeLLM(scan=reply, **kw)
    env = await make_env(llm, results=agent)
    env.llm = llm
    return env


async def test_a_photo_becomes_draft_lines_and_nothing_is_saved(make_env):
    env = await scanning(make_env, GOOD)
    status, out = await post_file(env, "/api/scan", "page.jpg", JPEG)
    assert status == 200 and set(out) == {"draft_id", "page", "rows"} and out["page"] == "Khata page, 8 November" and out["draft_id"].startswith("scan_")
    assert [set(r) for r in out["rows"]] == [{"id", "party", "detail", "amount", "confidence"}] * 3 and out["rows"][0]["amount"] == 24000.0 and out["rows"][2]["confidence"] == 0.71
    assert env.app[STORE]._one("SELECT COUNT(*) AS n FROM entries WHERE status = 'confirmed'")["n"] == 0
    call = env.llm.calls[0]
    assert call["component"] == "vision" and call["schema"] == "scan" and call["system"] == prompts.load("scan")
    parts = call["messages"][0]["content"]
    assert parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,") and "Never guess" in call["system"]
    row = env.app[STORE]._one("SELECT channel, status, query FROM ai_requests")
    assert (row["channel"], row["status"], row["query"]) == ("scan", "ok", "[photo]")


async def test_confirming_the_batch_saves_only_the_kept_lines(make_env):
    env = await scanning(make_env, GOOD)
    _, out = await post_file(env, "/api/scan", "page.png", PNG)
    keep = [out["rows"][0]["id"], out["rows"][2]["id"]]
    status, done = await env.call("POST", f"/api/entries/{out['draft_id']}/confirm", {"keep": keep})
    assert status == 200 and done == {"ok": True, "status": "confirmed", "count": 2}
    states = {r["id"]: r["status"] for r in env.app[STORE]._all("SELECT id, status FROM entries")}
    assert [states[i] for i in keep] == ["confirmed", "confirmed"] and states[out["rows"][1]["id"]] == "cancelled"
    assert (await env.call("POST", f"/api/entries/{out['draft_id']}/confirm", {}))[0] == 404          # the batch is settled


async def test_confirming_without_a_keep_list_saves_everything(make_env):
    env = await scanning(make_env, GOOD)
    _, out = await post_file(env, "/api/scan", "page.jpg", JPEG)
    assert (await env.call("POST", f"/api/entries/{out['draft_id']}/confirm", {}))[1]["count"] == 3


async def test_a_salesman_scanning_a_big_line_sends_it_for_approval(make_env):
    env = await scanning(make_env, GOOD)
    env.add_user("salesman1", "salesman")
    token = await env.login("salesman1")
    await env.call("POST", "/api/settings", {"approvalLimit": 30000})
    _, out = await post_file(env, "/api/scan", "page.jpg", JPEG, token=token)
    await env.call("POST", f"/api/entries/{out['draft_id']}/confirm", {}, token=token)
    states = sorted(r["status"] for r in env.app[STORE]._all("SELECT status FROM entries"))
    assert states == ["awaiting_approval", "confirmed", "confirmed"]


async def test_a_batch_belongs_to_its_tenant(make_env):
    env = await scanning(make_env, GOOD)
    _, out = await post_file(env, "/api/scan", "page.jpg", JPEG)
    _, other = await env.other_tenant()
    assert (await env.call("POST", f"/api/entries/{out['draft_id']}/confirm", {}, token=other))[0] == 404


async def test_unreadable_lines_are_dropped_and_confidence_is_clamped(make_env):
    env = await scanning(make_env, page(("A", "ok", 100, "sale", False, 7), ("B", "no amount", 0, "sale", False, 0.9), ("", "", 500, "sale", False, 0.9), ("C", "negative", -5, "sale", False, 0.9)))
    _, out = await post_file(env, "/api/scan", "page.jpg", JPEG)
    assert [r["party"] for r in out["rows"]] == ["A"] and out["rows"][0]["confidence"] == 1.0


async def test_a_page_with_nothing_readable_is_a_422_and_the_row_count_is_capped(make_env):
    env = await scanning(make_env, page(("A", "x", 0, "sale", False, 0.9)))
    assert (await post_file(env, "/api/scan", "page.jpg", JPEG))[0] == 422
    many = await scanning(make_env, page(*[(f"P{i}", "x", 10 + i, "sale", False, 0.9) for i in range(40)]))
    assert len((await post_file(many, "/api/scan", "page.jpg", JPEG))[1]["rows"]) == 30


async def test_scan_input_validation(make_env):
    env = await scanning(make_env, GOOD)
    assert (await post_file(env, "/api/scan", "page.jpg", b"GIF89a-not-allowed"))[0] == 415           # the real bytes decide, not the file name
    assert (await post_file(env, "/api/scan", "page.jpg", b"%PDF-1.4 hello"))[0] == 415
    assert (await post_file(env, "/api/scan", "page.jpg", JPEG + b"\x00" * (4 * 1024 * 1024)))[0] == 413
    assert (await post_file(env, "/api/scan", "page.jpg", JPEG, field="image"))[0] == 200
    assert (await post_file(env, "/api/scan", "page.jpg", JPEG, field="nope"))[0] == 400
    env.add_user("viewer1", "viewer")
    assert (await post_file(env, "/api/scan", "page.jpg", JPEG, token=await env.login("viewer1")))[0] == 403


@pytest.mark.parametrize("failure, status", [(LLMUnavailable("down"), 503), (LLMRejected("image input is not supported"), 422)])
async def test_model_failures_are_clean_and_logged(make_env, failure, status):
    env = await scanning(make_env, failure)
    code, out = await post_file(env, "/api/scan", "page.jpg", JPEG)
    assert code == status and out["error"]
    assert env.app[STORE]._one("SELECT status FROM ai_requests")["status"] == "error" and env.app[STORE]._one("SELECT COUNT(*) AS n FROM entries")["n"] == 0


async def test_scan_without_a_model_is_501_so_the_app_shows_its_sample_state(make_env):
    env = await make_env(FakeLLM(enabled=False), results=agent)
    assert (await post_file(env, "/api/scan", "page.jpg", JPEG))[0] == 501
