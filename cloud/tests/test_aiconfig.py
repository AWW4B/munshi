import json

import pytest
from munshi_cloud.aiconfig import estimate_cost, load_ai_config, model_caps


def test_defaults_are_the_requested_initial_configuration():
    cfg = load_ai_config({})
    assert (cfg.primary.provider, cfg.primary.model) == ("openai", "gpt-4o-mini")
    assert cfg.primary.window == 128_000
    assert cfg.memory.compaction_threshold == 0.60
    assert cfg.default_language == "ur" and cfg.languages == ("ur", "en", "pa", "ps")
    assert cfg.stt.model == "grok-voice-transcribe-2.0" and cfg.tts.voice == "eve"


def test_env_overrides_file_which_overrides_defaults(tmp_path):
    path = tmp_path / "ai.json"
    path.write_text(json.dumps({"primary": {"model": "gpt-6-luna", "temperature": 0.5}, "memory": {"keep_recent_messages": 4}}))
    cfg = load_ai_config({"MUNSHI_AI_CONFIG": str(path), "MUNSHI_LLM_MODEL": "gpt-4o"})
    assert cfg.primary.model == "gpt-4o"            # env beats file
    assert cfg.primary.temperature == 0.5           # file beats default
    assert cfg.memory.keep_recent_messages == 4
    assert cfg.memory.compaction_max_tokens == 8_000


def test_type_coercion():
    cfg = load_ai_config({"MUNSHI_LLM_TEMPERATURE": "0.7", "MUNSHI_LLM_MAX_RETRIES": "5", "MUNSHI_CONFIDENCE_ALWAYS_CONFIRM_WRITES": "false",
                          "MUNSHI_MEMORY_COMPACTION_THRESHOLD": "0.5", "MUNSHI_LANGUAGES": "ur, en"})
    assert cfg.primary.temperature == 0.7 and cfg.primary.max_retries == 5
    assert cfg.policy.always_confirm_writes is False and cfg.memory.compaction_threshold == 0.5
    assert cfg.languages == ("ur", "en")


def test_memory_and_compaction_instances_inherit_primary_unless_overridden():
    cfg = load_ai_config({"MUNSHI_LLM_MODEL": "gpt-6-luna"})
    assert cfg.memory_manager.model == cfg.compaction.model == "gpt-6-luna"
    cfg = load_ai_config({"MUNSHI_LLM_MODEL": "gpt-6-luna", "MUNSHI_COMPACTION_LLM_MODEL": "gpt-4o-mini"})
    assert cfg.compaction.model == "gpt-4o-mini" and cfg.memory_manager.model == "gpt-6-luna"
    assert cfg.compaction.reasoning_effort == "low" and cfg.primary.reasoning_effort == "none"


def test_describe_never_contains_key_values(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-super-secret-value")
    monkeypatch.setenv("XAI_API_KEY", "xai-another-secret-value")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-third-secret-value")
    cfg = load_ai_config({})
    text = json.dumps(cfg.describe())
    assert "super-secret" not in text and "another-secret" not in text and "third-secret" not in text
    assert cfg.describe()["primary"]["credentials"] == "configured" and cfg.describe()["stt"]["credentials"] == "configured"
    assert "sk-test" not in repr(cfg)


def test_missing_credentials_are_reported_not_raised(monkeypatch):
    for name in ("OPENAI_API_KEY", "XAI_API_KEY", "GROQ_API_KEY", "AZURE_SPEECH_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    cfg = load_ai_config({})
    assert not cfg.primary.configured and not cfg.stt.configured and not cfg.tts.configured
    assert cfg.describe()["primary"]["credentials"] == "missing"


def test_keys_in_the_config_file_are_rejected(tmp_path):
    path = tmp_path / "ai.json"
    path.write_text(json.dumps({"primary": {"api_key": "sk-nope"}}))
    with pytest.raises(ValueError, match="environment variables"):
        load_ai_config({"MUNSHI_AI_CONFIG": str(path)})
    path.write_text(json.dumps({"memory": {"compaction_max_tokens": 4000}}))  # a legitimate field containing the word "tokens"
    assert load_ai_config({"MUNSHI_AI_CONFIG": str(path)}).memory.compaction_max_tokens == 4000


def test_model_capabilities():
    assert model_caps("openai", "gpt-4o-mini")["temperature"] is True
    luna = model_caps("openai", "gpt-6-luna")
    assert luna["temperature"] is False and luna["reasoning_effort"] is True and luna["max_tokens_param"] == "max_completion_tokens"
    assert model_caps("openai", "some-future-model")["temperature"] is True  # conservative default


def test_tts_routes_pick_provider_and_voice_per_language(monkeypatch):
    cfg = load_ai_config({"MUNSHI_TTS_ROUTES": "en:xai:ara,ur:azure,ps:azure:ps-AF-GulNawazNeural", "MUNSHI_TTS_REGION": "uaenorth"})
    assert (cfg.tts_for("en").provider, cfg.tts_for("en").voice) == ("xai", "ara")
    urdu = cfg.tts_for("ur")
    assert (urdu.provider, urdu.voice, urdu.region) == ("azure", "", "uaenorth")  # speech.py supplies the default Urdu voice
    assert cfg.tts_for("ps").voice == "ps-AF-GulNawazNeural"
    assert cfg.tts_for("pa").provider == "xai"  # no route: the default provider


def test_stt_routes_pashto_and_punjabi_to_azure_only_when_configured(monkeypatch):
    monkeypatch.delenv("AZURE_SPEECH_KEY", raising=False)
    cfg = load_ai_config({"MUNSHI_STT_REGION": "uaenorth"})
    assert cfg.stt_for("ps").provider == "xai"      # no Azure key: stay on xAI
    monkeypatch.setenv("AZURE_SPEECH_KEY", "azure-test")
    assert cfg.stt_for("ps").provider == "azure" and cfg.stt_for("pa").provider == "azure"
    assert cfg.stt_for("ur").provider == "xai" and cfg.stt_for(None).provider == "xai"


def test_cost_estimate_and_price_override(monkeypatch):
    assert estimate_cost("gpt-4o-mini", 1_000_000, 1_000_000) == pytest.approx(0.75)
    assert estimate_cost("unknown-model", 1000, 1000) == 0
    monkeypatch.setenv("MUNSHI_PRICE_GPT_4O_MINI", "1,2")
    assert estimate_cost("gpt-4o-mini", 1_000_000, 1_000_000) == pytest.approx(3.0)
