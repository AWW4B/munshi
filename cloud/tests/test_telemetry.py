import time

import pytest
from munshi_cloud.aiconfig import PrivacyConfig
from munshi_cloud.llm import CallRecord, Trace
from munshi_cloud.store import Store
from munshi_cloud.telemetry import Telemetry, new_request_id, redact, scrub_secrets, session_ref


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("call Bilal on 0300-1234567 today", "call Bilal on [phone] today"),
        ("whatsapp +92 300 1234567 please", "whatsapp [phone] please"),
        ("number 03001234567", "number [phone]"),
        ("0092 300 1234567", "[phone]"),
        ("CNIC 35202-1234567-1 is mine", "CNIC [cnic] is mine"),
        ("mail bilal@example.com now", "mail [email] now"),
        ("card 4111 1111 1111 1111 ok", "card [number] ok"),
        ("my key is sk-abcdefghijklmnop1234", "my key is [secret]"),
        ("xai-0123456789abcdefghij leaked", "[secret] leaked"),
        ("Authorization: Bearer abcdef1234567890xyz", "Authorization: Bearer [secret]"),
        ("aaj ki bikri kitni hai", "aaj ki bikri kitni hai"),
    ],
)
def test_redaction(raw, expected):
    assert redact(raw) == expected


def test_scrub_removes_secrets_but_leaves_other_personal_data():
    assert scrub_secrets("0300-1234567 and sk-abcdefghijklmnop1234") == "0300-1234567 and [secret]"


def make(tmp_path, mode="redacted", days=30, vault=True):
    from munshi_cloud.kms import LocalKms
    from munshi_cloud.observability import ContentVault

    store = Store(str(tmp_path / "t.sqlite"))
    return Telemetry(store, PrivacyConfig(log_content=mode, retention_days=days), ContentVault(store, LocalKms(tmp_path / "kms")) if vault else None), store


def sample_trace():
    trace = Trace()
    trace.add(CallRecord("interpreter", "openai", "gpt-4o-mini", "ok", 300, 80, ttft_ms=420, total_ms=900, retries=1, cost_usd=0.0001))
    trace.add(CallRecord("composer", "openai", "gpt-4o-mini", "ok", 100, 40, ttft_ms=300, total_ms=500, cost_usd=0.00004))
    trace.add(CallRecord("memory_manager", "openai", "gpt-4o-mini", "ok", 500, 100, total_ms=1200))
    trace.add(CallRecord("compaction", "openai", "gpt-4o-mini", "ok", 2000, 400, total_ms=3000))
    trace.time("stt_ms", 650)
    trace.time("memory_ms", 4)
    return trace


def test_record_writes_request_and_calls_in_one_go(tmp_path):
    tel, store = make(tmp_path)
    rid = new_request_id()
    tel.record(rid, sample_trace(), tenant_id="t1", user_id="u1", channel="voice", query="Call 0300-1234567", language="ur",
               status="ok", output="done", route="llm", total_ms=1700)
    row = store._one("SELECT * FROM ai_requests WHERE id = ?", (rid,))
    assert row["query"] == "Call [phone]" and row["language"] == "ur" and row["channel"] == "voice"
    assert (row["input_tokens"], row["output_tokens"]) == (400, 120)        # primary calls only
    assert row["memory_tokens"] == 600 and row["compaction_tokens"] == 2400  # the two instances are accounted separately
    assert row["ttft_ms"] == 420 and row["retries"] == 1 and row["stt_ms"] == 650 and row["memory_ms"] == 4
    assert row["provider"] == "openai" and row["model"] == "gpt-4o-mini" and row["cost_usd"] > 0
    calls = store._all("SELECT component FROM ai_calls WHERE request_id = ?", (rid,))
    assert sorted(c["component"] for c in calls) == ["compaction", "composer", "interpreter", "memory_manager"]


def test_none_mode_stores_no_content(tmp_path):
    tel, store = make(tmp_path, "none")
    tel.record("r1", Trace(), tenant_id="t", user_id="u", channel="text", query="secret question", output="secret answer", status="ok")
    row = store._one("SELECT query, output FROM ai_requests WHERE id = 'r1'")
    assert row["query"] is None and row["output"] is None


def test_full_mode_keeps_the_raw_text_only_encrypted_and_still_scrubs_secrets(tmp_path):
    tel, store = make(tmp_path, "full")
    tel.record("r1", Trace(), tenant_id="t", user_id="u", channel="text", query="call 0300-1234567 key sk-abcdefghijklmnop1234", status="ok",
               error="HTTP 401 Bearer abcdef1234567890xyz rejected")
    row = store._one("SELECT query, query_ct, key_month, error FROM ai_requests WHERE id = 'r1'")
    assert row["query"] == "call [phone] key [secret]"                                     # the clear column is always redacted
    assert b"0300" not in bytes(row["query_ct"])
    raw = tel.vault.open(row["query_ct"], "r1|query", row["key_month"])
    assert "0300-1234567" in raw and "sk-abcdef" not in raw                                # decrypts to the raw text, secrets still scrubbed
    with pytest.raises(Exception):
        tel.vault.open(row["query_ct"], "r2|query", row["key_month"])                      # a ciphertext copied to another request will not open
    assert "abcdef1234567890xyz" not in row["error"]


def test_full_mode_without_a_key_service_never_stores_raw_text(tmp_path):
    tel, store = make(tmp_path, "full", vault=False)
    tel.record("r1", Trace(), tenant_id="t", user_id="u", channel="text", query="call 0300-1234567", status="ok")
    row = store._one("SELECT query, query_ct FROM ai_requests WHERE id = 'r1'")
    assert row["query"] == "call [phone]" and row["query_ct"] is None


def test_failed_calls_keep_their_error_without_secrets(tmp_path):
    tel, store = make(tmp_path)
    trace = Trace()
    trace.add(CallRecord("interpreter", "openai", "gpt-4o-mini", "error", retries=2, total_ms=100, error="HTTP 401 Bearer abcdef1234567890xyz"))
    tel.record("r1", trace, tenant_id="t", user_id="u", channel="text", status="error")
    assert "abcdef1234567890xyz" not in store._one("SELECT error FROM ai_calls")["error"]


def test_purge_removes_old_rows_only(tmp_path):
    tel, store = make(tmp_path, days=30)
    old = time.time() - 40 * 86400
    tel.record("old", sample_trace(), tenant_id="t", user_id="u", channel="text", status="ok", created_at=old)
    tel.record("new", sample_trace(), tenant_id="t", user_id="u", channel="text", status="ok")
    store.extend("")  # no-op, keeps API honest
    with store._tx() as c:
        c.execute("UPDATE ai_calls SET created_at = ? WHERE request_id = 'old'", (old,))
    assert tel.purge() == 1
    assert [r["id"] for r in store._all("SELECT id FROM ai_requests")] == ["new"]
    assert store._one("SELECT COUNT(*) AS n FROM ai_calls WHERE request_id = 'old'")["n"] == 0


def test_feedback_is_scoped_to_the_owner_of_the_request(tmp_path):
    tel, store = make(tmp_path)
    tel.record("r1", Trace(), tenant_id="t", user_id="u1", channel="text", status="ok")
    assert tel.mark_feedback("r1", "u2", "down") is False
    assert tel.mark_feedback("r1", "u1", "corrected", corrected=True) is True
    row = store._one("SELECT feedback, user_corrected FROM ai_requests WHERE id = 'r1'")
    assert (row["feedback"], row["user_corrected"]) == ("corrected", 1)


def test_late_speech_call_is_attached_to_its_request(tmp_path):
    tel, store = make(tmp_path)
    tel.record("r1", Trace(), tenant_id="t", user_id="u", channel="text", status="ok")
    tel.add_call("r1", CallRecord("tts", "xai", "eve", "ok", total_ms=800, cost_usd=0.001, units=120), "tts_ms")
    row = store._one("SELECT tts_ms, tts_chars, cost_usd FROM ai_requests WHERE id = 'r1'")
    assert (row["tts_ms"], row["tts_chars"]) == (800, 120) and row["cost_usd"] == pytest.approx(0.001)
    assert tel.request_owner("r1") == "u" and tel.request_owner("nope") is None


def test_session_reference_is_a_hash_not_the_token():
    ref = session_ref("super-secret-session-token")
    assert ref and "secret" not in ref and len(ref) == 16 and session_ref(None) is None


def test_quality_summary_and_cost_by_tenant(tmp_path):
    tel, _ = make(tmp_path)
    for i, (status, confirm, corrected) in enumerate([("ok", 0, 0), ("ok", 1, 0), ("error", 0, 0), ("ok", 1, 1)]):
        tel.record(f"r{i}", sample_trace(), tenant_id="t1", user_id="u", channel="voice", status=status, needed_confirmation=confirm,
                   user_corrected=corrected, stt_confidence=0.8, total_ms=1000)
    q = tel.quality_summary(0)
    assert q["requests"] == 4 and q["failed"] == 1 and q["confirmations"] == 2 and q["corrections"] == 1
    assert q["stt_confidence"] == pytest.approx(0.8)
    assert tel.cost_by_tenant(0)[0]["tenant_id"] == "t1"
