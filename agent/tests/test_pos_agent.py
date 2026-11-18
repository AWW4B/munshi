"""The new POS agent end to end, on the shop PC, with the model replaced: choose a database, review the mapping,
answer the fixed screens without a model, and answer free-text questions through a stand-in for the cloud proxy."""

from __future__ import annotations

import json
import sqlite3

import pytest

from munshi_agent.pos import nl2sql, scan
from munshi_agent.pos import profile as P
from munshi_agent.pos.agent import AgentError, AgentUnavailable, PosAgent
from munshi_agent.pos.rag import LocalEmbedder, Rag, build_docs
from pos_fixtures import BUILDERS, CUSTOMERS, TODAY


class FakeChat:
    """The cloud AI proxy, stood in for. Replies in turn, and records exactly what was sent."""

    def __init__(self, *replies):
        self.replies, self.sent = list(replies), []

    def __call__(self, *, messages, json_mode=False, temperature=0, **kwargs):
        self.sent.append({"messages": messages, "json_mode": json_mode, **kwargs})
        return self.replies.pop(0)


def sql_reply(sql):
    return json.dumps({"sql": sql, "reason": ""})


@pytest.fixture
def nexopos_agent(tmp_path):
    path = BUILDERS["nexopos"](tmp_path / "pos.db")
    agent = PosAgent(tmp_path / "agent", embedder=LocalEmbedder.__new__(LocalEmbedder))
    agent._embedder.model, agent._embedder.name = None, "hashing"
    agent.use("file", str(path))
    return agent, path


# ---------------------------------------------------------------------------- choosing and connecting
def test_nothing_is_connected_at_first(tmp_path):
    agent = PosAgent(tmp_path / "agent")
    assert agent.is_online() is False
    with pytest.raises(AgentUnavailable):
        agent.query({"dataset": "sales", "select": [{"column": "total"}], "limit": 1})


def test_connecting_a_known_pos_suggests_its_template(nexopos_agent):
    agent, _ = nexopos_agent
    view = agent.mapping_view()
    assert view["connected"] and view["template"] == "nexopos"
    assert "sales" in view["datasets"] and "stock" in view["datasets"]


def test_a_file_that_is_not_a_database_is_refused(tmp_path):
    bogus = tmp_path / "notes.db"
    bogus.write_text("not sqlite")
    with pytest.raises(AgentError, match="SQLite"):
        PosAgent(tmp_path / "agent").use("file", str(bogus))


def test_state_survives_a_restart(nexopos_agent, tmp_path):
    agent, _ = nexopos_agent
    again = PosAgent(tmp_path / "agent")
    assert again.mapping_view()["template"] == "nexopos"
    assert again.is_online()


def test_the_shops_own_database_is_a_source_like_any_other(tmp_path):
    from munshi_agent.localdb.db import ShopDatabase

    db, _ = ShopDatabase.open_with_keyfile(tmp_path / "shop", allow_plaintext=True)
    try:
        agent = PosAgent(tmp_path / "agent", shop_reader=db.reader)
        view = agent.use("shop")
        assert view["template"] == "munshi_default"
        result = agent.query({"dataset": "sales", "select": [{"column": "total", "agg": "count", "as": "n"}], "limit": 1})
        assert result["rows"] == [[0]], "a new shop starts empty"
    finally:
        db.close()


# ---------------------------------------------------------------------------- fixed screens: no model
def test_a_fixed_screen_query_is_answered_without_any_model(nexopos_agent):
    agent, _ = nexopos_agent
    assert agent.chat is None
    result = agent.query({"dataset": "sales", "select": [{"column": "total", "agg": "sum", "as": "t"}], "limit": 1}, TODAY)
    assert result["type"] == "result" and result["rows"] == [[3695.0]]
    assert {"columns", "rows", "truncated", "elapsed_ms"} <= set(result)


def test_a_screen_whose_mapping_is_not_ready_says_why(tmp_path):
    path = BUILDERS["custom"](tmp_path / "pos.db")
    agent = PosAgent(tmp_path / "agent")
    agent.use("file", str(path))
    with pytest.raises(AgentError) as raised:
        agent.query({"dataset": "sales", "select": [{"column": "total"}], "limit": 1})
    assert raised.value.code == "unmapped" and "review" in raised.value.message


def test_confirming_the_mapping_brings_the_screens_on(tmp_path):
    path = BUILDERS["custom"](tmp_path / "pos.db")
    agent = PosAgent(tmp_path / "agent")
    agent.use("file", str(path))
    agent.confirm_mapping({"sale": {"filters": [{"column": "state", "op": "eq", "values": ["posted"]}]}})
    result = agent.query({"dataset": "sales", "select": [{"column": "total", "agg": "sum", "as": "t"}], "limit": 1}, TODAY)
    assert result["rows"] == [[3695.0]]


def test_a_schema_change_on_disk_is_noticed_and_the_screen_held(nexopos_agent):
    agent, path = nexopos_agent
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE nexopos_orders RENAME COLUMN total TO grand_total")
    agent._checked_at = 0                                    # as if the 30-second interval had passed
    with pytest.raises(AgentError) as raised:
        agent.query({"dataset": "sales", "select": [{"column": "total"}], "limit": 1})
    assert raised.value.code == "unmapped"
    assert agent.mapping_view()["stale"] is True


def test_a_bad_spec_is_rejected_before_anything_runs(nexopos_agent):
    agent, _ = nexopos_agent
    with pytest.raises(AgentError) as raised:
        agent.query({"dataset": "users_passwords", "select": [{"column": "password"}]})
    assert raised.value.code == "rejected"


# ---------------------------------------------------------------------------- free-text questions
def test_questions_need_the_cloud_link(nexopos_agent):
    agent, _ = nexopos_agent
    agent.allow_tables(["nexopos_orders"])
    with pytest.raises(AgentError) as raised:
        agent.ask("total sales?")
    assert raised.value.code == "no_model"


def test_a_question_is_answered_with_sql_the_model_wrote_and_run_here(nexopos_agent, monkeypatch):
    agent, _ = nexopos_agent
    agent.allow_tables(["nexopos_orders", "nexopos_users"])
    monkeypatch.setenv("MUNSHI_AGENT_SEND_ROWS", "on")
    agent.chat = FakeChat(sql_reply("SELECT ROUND(SUM(total), 2) AS total FROM nexopos_orders WHERE payment_status != 'hold'"),
                          "Your sales come to 3695.")
    out = agent.ask("what are my total sales?")
    assert out["answer"] == "Your sales come to 3695."
    assert out["rows"] == [[3695.0]] and out["rows_sent_to_model"] == 1


def test_the_schema_context_carries_names_not_customer_data(nexopos_agent):
    agent, _ = nexopos_agent
    agent.allow_tables(["nexopos_orders", "nexopos_users"])
    agent.chat = chat = FakeChat(sql_reply("SELECT COUNT(*) AS n FROM nexopos_users"), "3")
    agent.ask("how many customers?")
    context = chat.sent[0]["messages"][0]["content"]
    assert "nexopos_users" in context and "first_name" in context
    for _, name, phone, _ in CUSTOMERS:
        assert name.split()[0] not in context and phone not in context


def test_with_the_switch_off_no_row_reaches_the_model(nexopos_agent, monkeypatch):
    agent, _ = nexopos_agent
    agent.allow_tables(["nexopos_users"])
    monkeypatch.setenv("MUNSHI_AGENT_SEND_ROWS", "off")
    agent.chat = chat = FakeChat(sql_reply("SELECT first_name FROM nexopos_users ORDER BY id"))
    out = agent.ask("list my customers")
    assert len(chat.sent) == 1, "only the SQL request may go out; the answer is phrased here"
    assert out["rows_sent_to_model"] == 0 and "Al-Shifa" in out["answer"]


def test_rows_sent_to_the_model_are_capped(nexopos_agent, monkeypatch, tmp_path):
    agent, path = nexopos_agent
    with sqlite3.connect(path) as conn:
        conn.executemany("INSERT INTO nexopos_users (username) VALUES (?)", [(f"u{i}",) for i in range(120)])
    agent.allow_tables(["nexopos_users"])
    monkeypatch.setenv("MUNSHI_AGENT_SEND_ROWS", "on")
    agent.chat = chat = FakeChat(sql_reply("SELECT username FROM nexopos_users"), "many")
    out = agent.ask("all usernames")
    assert out["rows_sent_to_model"] == nl2sql.MAX_ROWS_TO_MODEL
    assert f"first {nl2sql.MAX_ROWS_TO_MODEL}" in chat.sent[1]["messages"][1]["content"]


def test_sql_that_fails_is_retried_once_with_the_error(nexopos_agent):
    agent, _ = nexopos_agent
    agent.allow_tables(["nexopos_orders"])
    agent.chat = chat = FakeChat(sql_reply("SELECT no_such_column FROM nexopos_orders"),
                                 sql_reply("SELECT COUNT(*) AS n FROM nexopos_orders"), "6 orders")
    out = agent.ask("how many orders?")
    assert out["rows"] == [[6]]
    assert "That failed" in chat.sent[1]["messages"][-1]["content"]


def test_the_model_saying_it_cannot_answer_is_passed_on(nexopos_agent):
    agent, _ = nexopos_agent
    agent.allow_tables(["nexopos_orders"])
    agent.chat = FakeChat(json.dumps({"sql": None, "reason": "There is no weather data."}))
    assert agent.ask("will it rain?")["answer"] == "There is no weather data."


# ---------------------------------------------------------------------------- what model-written SQL may do
@pytest.mark.parametrize("sql", [
    "DELETE FROM nexopos_orders",
    "UPDATE nexopos_orders SET total = 0",
    "SELECT 1; DROP TABLE nexopos_orders",
    "PRAGMA table_info(nexopos_orders)",
    "ATTACH DATABASE 'x' AS y",
    "SELECT load_extension('evil')",
    "WITH x AS (SELECT 1) DELETE FROM nexopos_orders",
])
def test_anything_but_one_select_is_refused(sql):
    with pytest.raises(nl2sql.Refused):
        nl2sql.safe(sql, ["nexopos_orders"])


def test_a_table_the_owner_did_not_allow_is_refused():
    with pytest.raises(nl2sql.Refused, match="not one you allowed"):
        nl2sql.safe("SELECT * FROM nexopos_users", ["nexopos_orders"])


def test_the_authorizer_refuses_a_table_outside_the_owners_choice_even_in_a_subquery(nexopos_agent):
    agent, path = nexopos_agent
    reads = nl2sql.readable(agent.state["profile"], ["nexopos_orders"])
    with pytest.raises(sqlite3.DatabaseError):
        nl2sql.run(lambda: P.readonly(path), "SELECT (SELECT phone FROM nexopos_users LIMIT 1) FROM nexopos_orders", reads)


def test_a_column_named_like_a_secret_is_never_readable(tmp_path):
    path = tmp_path / "s.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE staff (id INTEGER PRIMARY KEY, name TEXT, password_hash TEXT, api_key TEXT)")
        conn.execute("INSERT INTO staff VALUES (1, 'a', 'x', 'y')")
    prof = P.introspect_path(path)
    reads = nl2sql.readable(prof, ["staff"])
    assert ("staff", "name") in reads and ("staff", "password_hash") not in reads and ("staff", "api_key") not in reads
    with pytest.raises(sqlite3.DatabaseError):
        nl2sql.run(lambda: P.readonly(path), "SELECT password_hash FROM staff", reads)


def test_results_are_capped_at_the_row_limit(nexopos_agent):
    agent, path = nexopos_agent
    with sqlite3.connect(path) as conn:
        conn.executemany("INSERT INTO nexopos_users (username) VALUES (?)", [(f"u{i}",) for i in range(300)])
    reads = nl2sql.readable(agent.state["profile"], ["nexopos_users"])
    _, rows = nl2sql.run(lambda: P.readonly(path), "SELECT username FROM nexopos_users", reads)
    assert len(rows) == nl2sql.MAX_ROWS


# ---------------------------------------------------------------------------- the schema index and the scan
def test_the_index_is_built_from_metadata_only(tmp_path):
    prof = P.introspect_path(BUILDERS["nexopos"](tmp_path / "pos.db"))
    docs = build_docs(prof, ["nexopos_orders", "nexopos_users", "nexopos_orders_products"])
    text = " ".join(d["text"] for d in docs)
    assert "nexopos_orders" in text and "Join nexopos_orders_products to nexopos_orders" in text
    for _, name, phone, _ in CUSTOMERS:
        assert name not in text and phone not in text


def test_retrieval_finds_the_table_a_question_is_about(tmp_path):
    prof = P.introspect_path(BUILDERS["custom"](tmp_path / "pos.db"))
    tables = [t["name"] for t in prof["tables"]]
    rag, embed = Rag(tmp_path / "rag.json"), LocalEmbedder.__new__(LocalEmbedder)
    embed.model, embed.name = None, "hashing"
    docs = build_docs(prof, tables)
    rag.set({"tables": tables}, docs, embed([d["text"] for d in docs]))
    top = rag.retrieve("total invoice amount by client", embed(["total invoice amount by client"])[0], k=3)
    assert any(d["table"] in ("tbl_invoice", "tbl_client") for d in top)


def test_a_verified_example_is_remembered(nexopos_agent):
    agent, _ = nexopos_agent
    agent.allow_tables(["nexopos_orders"])
    agent.feedback("sales today", "SELECT SUM(total) FROM nexopos_orders")
    assert any(d["kind"] == "example" for d in agent.rag.d["docs"])


def test_feedback_cannot_smuggle_a_write_into_the_examples(nexopos_agent):
    agent, _ = nexopos_agent
    agent.allow_tables(["nexopos_orders"])
    with pytest.raises(nl2sql.Refused):
        agent.feedback("x", "DELETE FROM nexopos_orders")


def test_the_scan_finds_a_pos_file_by_its_table_names(tmp_path):
    folder = tmp_path / "Programs" / "MyPOS"
    folder.mkdir(parents=True)
    BUILDERS["custom"](folder / "data.db")
    (folder / "notes.db").write_text("not sqlite")
    found = scan.scan(roots=[tmp_path], max_seconds=10)
    assert [c["path"] for c in found["candidates"]] == [str(folder / "data.db")]


def test_the_scan_reads_no_rows(tmp_path, monkeypatch):
    path = BUILDERS["custom"](tmp_path / "pos.db")
    seen = []
    real = sqlite3.connect

    class Watch:
        def __init__(self, conn):
            self.conn = conn

        def execute(self, sql, *a):
            seen.append(sql)
            return self.conn.execute(sql, *a)

        def close(self):
            self.conn.close()

    monkeypatch.setattr(scan.sqlite3, "connect", lambda *a, **k: Watch(real(*a, **k)))
    assert scan.sqlite_score(path) > 0
    assert seen == ["SELECT name FROM sqlite_master WHERE type = 'table'"]
