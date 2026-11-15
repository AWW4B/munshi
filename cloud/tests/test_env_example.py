"""Every setting the code reads is documented in .env.example, and the file holds no real secrets."""

import re
from dataclasses import fields
from pathlib import Path

from munshi_cloud import aiconfig

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / ".env.example").read_text(encoding="utf-8")
DECLARED = set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", TEXT, re.MULTILINE))


def test_every_ai_setting_has_a_variable_in_the_template():
    expected = set()
    for prefix, cls in [("MUNSHI_LLM", aiconfig.ModelConfig), ("MUNSHI_MEMORY_LLM", aiconfig.ModelConfig), ("MUNSHI_COMPACTION_LLM", aiconfig.ModelConfig),
                        ("MUNSHI_STT", aiconfig.SpeechConfig), ("MUNSHI_TTS", aiconfig.SpeechConfig), ("MUNSHI_CONFIDENCE", aiconfig.ConfidencePolicy),
                        ("MUNSHI_MEMORY", aiconfig.MemoryConfig), ("MUNSHI_PRIVACY", aiconfig.PrivacyConfig)]:
        expected |= {f"{prefix}_{f.name}".upper() for f in fields(cls)}
    # the second and third model blocks inherit most fields from the primary one, so only their distinguishing fields need a line
    optional = {f"{p}_{n}".upper() for p in ("MUNSHI_MEMORY_LLM", "MUNSHI_COMPACTION_LLM") for n in ("temperature", "timeout_s", "max_retries", "base_url", "context_window", "reasoning_effort", "max_output_tokens", "provider", "model")}
    optional |= {"MUNSHI_STT_VOICE", "MUNSHI_STT_RATE", "MUNSHI_STT_AUDIO_FORMAT", "MUNSHI_STT_TIMEOUT_S", "MUNSHI_STT_ROUTES", "MUNSHI_TTS_TIMEOUT_S", "MUNSHI_TTS_MODEL",
                 "MUNSHI_LLM_BASE_URL", "MUNSHI_LLM_CONTEXT_WINDOW"}
    missing = sorted(name for name in expected - optional if name not in DECLARED)
    assert not missing, f".env.example is missing: {missing}"


def test_provider_keys_and_other_documented_variables_are_present():
    for name in ("OPENAI_API_KEY", "XAI_API_KEY", "GROQ_API_KEY", "AZURE_SPEECH_KEY", "MUNSHI_ALLOW_SAMPLE_DATA", "MUNSHI_WHATSAPP_PROVIDER", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID",
                 "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_REMINDER_TEMPLATE", "TWILIO_ACCOUNT_SID", "MUNSHI_TIMEZONE", "MUNSHI_PLANS", "MUNSHI_USD_PKR", "MUNSHI_TTS_ROUTES"):
        assert name in DECLARED, name


def test_the_template_contains_no_real_secrets():
    for line in TEXT.splitlines():
        match = re.match(r"^([A-Z0-9_]*(?:_KEY|_SECRET|_TOKEN|_PASSWORD))=(.*)$", line)    # names that hold credentials (not MAX_OUTPUT_TOKENS)
        if match:
            assert match.group(2).split("#")[0].strip() == "", f"{match.group(1)} must be empty in the template"
    assert not re.search(r"\b(?:sk|xai)-[A-Za-z0-9_\-]{12,}", TEXT)


def test_the_real_env_file_is_ignored_by_git():
    assert re.search(r"^\.env$", (ROOT / ".gitignore").read_text(encoding="utf-8"), re.MULTILINE)
