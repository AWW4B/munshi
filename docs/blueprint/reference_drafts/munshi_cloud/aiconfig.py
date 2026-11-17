"""One place for every AI, speech and privacy setting.

Nothing else in the code base names a model, a provider, an API key or a threshold.
Values come from environment variables. Optionally, a JSON file named by MUNSHI_AI_CONFIG
supplies them, and environment variables still win. See `.env.example` for every variable.

    cfg = load_ai_config()
    cfg.primary.model        -> "gpt-4o-mini"
    cfg.memory_manager       -> the Instance 1 model settings
    cfg.compaction           -> the Instance 2 model settings
    cfg.stt / cfg.tts        -> speech providers, chosen independently
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path

# Context windows (tokens) of models we know about, for the compaction trigger.
# Override with MUNSHI_LLM_CONTEXT_WINDOW when using a model that is not listed.
CONTEXT_WINDOWS = {
    "gpt-4o-mini": 128_000,
    "gpt-4o": 128_000,
    "gpt-4.1-mini": 1_047_576,
    "gpt-4.1": 1_047_576,
    "claude-opus-5-5": 1_000_000,
    "claude-sonnet-5-5": 1_000_000,
    "claude-haiku-5-5": 200_000,
}

# USD per 1M tokens (input, output), for cost estimates on the developer portal only.
# These are estimates. Check the provider's pricing page and override with MUNSHI_PRICE_<MODEL>="in,out".
TOKEN_PRICES = {"gpt-4o-mini": (0.15, 0.60), "gpt-4o": (2.50, 10.00)}
# Speech: USD per hour of audio (STT) and per 1M characters (TTS). Same caveat.
SPEECH_PRICES = {"xai:stt": 0.10, "xai:tts": 15.00, "openai:tts": 15.00, "openai:stt": 0.36, "azure:tts": 16.00, "azure:stt": 1.00}

PROVIDER_KEY_ENV = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "xai": "XAI_API_KEY", "azure": "AZURE_SPEECH_KEY"}


@dataclass(frozen=True)
class ModelConfig:
    provider: str = "openai"
    model: str = "gpt-4o-mini"
    temperature: float = 0.2
    max_output_tokens: int = 800
    timeout_s: float = 30.0
    max_retries: int = 2
    base_url: str = ""          # empty = the provider's public endpoint
    context_window: int = 0     # 0 = look up CONTEXT_WINDOWS

    @property
    def api_key(self) -> str:
        """Read at call time and never stored on the object, so it cannot leak through repr or logs."""
        return os.environ.get(PROVIDER_KEY_ENV.get(self.provider, ""), "")

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    @property
    def window(self) -> int:
        return self.context_window or CONTEXT_WINDOWS.get(self.model, 128_000)


@dataclass(frozen=True)
class SpeechConfig:
    provider: str = "xai"       # xai | openai | azure | browser (browser = the app's built-in Web Speech fallback)
    model: str = ""             # STT: grok-voice-transcribe-2.0 / gpt-4o-transcribe. TTS: gpt-4o-mini-tts (xAI TTS takes no model id)
    voice: str = ""             # TTS voice id: xAI eve|ara|rex..., OpenAI alloy|coral..., Azure ur-PK-UzmaNeural...
    language: str = "ur"        # default language hint
    rate: float = 1.0           # TTS speed multiplier
    audio_format: str = "mp3"   # TTS output codec
    timeout_s: float = 30.0
    region: str = ""            # Azure only

    @property
    def api_key(self) -> str:
        return os.environ.get(PROVIDER_KEY_ENV.get(self.provider, ""), "")

    @property
    def configured(self) -> bool:
        return self.provider != "browser" and bool(self.api_key)


@dataclass(frozen=True)
class ConfidencePolicy:
    """Below any threshold, Munshi asks the user to confirm instead of acting.

    The STT figure is the provider's own (word-level average). The language and interpretation figures are
    the model's self-reported estimates, blended with deterministic checks. None of them is a calibrated
    probability, so the thresholds are tuned from the evaluation set and from user corrections, not read as odds.
    """
    stt_min: float = 0.70
    language_min: float = 0.60
    interpretation_min: float = 0.65
    translation_min: float = 0.60
    always_confirm_writes: bool = True   # entries (sales, payments) are always read back before saving


@dataclass(frozen=True)
class MemoryConfig:
    compaction_threshold: float = 0.60   # fraction of the primary model's context window
    keep_recent_messages: int = 6        # never compacted, so the latest turns stay verbatim
    context_budget_tokens: int = 1_200   # memory package attached to each primary-model call
    manager_every_n_turns: int = 8       # memory manager also runs on explicit signals (see memory/manager.py)
    episodic_ttl_days: int = 180
    session_ttl_hours: int = 12
    working_ttl_minutes: int = 30
    pending_confirmation_below: float = 0.75  # memory writes below this confidence wait for the user


@dataclass(frozen=True)
class PrivacyConfig:
    log_content: str = "redacted"        # full | redacted | none: how much question/answer text the request log keeps
    retention_days: int = 30             # request logs older than this are purged
    memory_retention_days: int = 365     # memories unused this long are purged


@dataclass(frozen=True)
class AIConfig:
    primary: ModelConfig = ModelConfig()
    memory_manager: ModelConfig = ModelConfig(temperature=0.0, max_output_tokens=700)
    compaction: ModelConfig = ModelConfig(temperature=0.0, max_output_tokens=1_500, timeout_s=60.0)
    stt: SpeechConfig = SpeechConfig(model="grok-voice-transcribe-2.0")
    tts: SpeechConfig = SpeechConfig(voice="eve")
    policy: ConfidencePolicy = ConfidencePolicy()
    memory: MemoryConfig = MemoryConfig()
    privacy: PrivacyConfig = PrivacyConfig()
    default_language: str = "ur"
    languages: tuple[str, ...] = ("ur", "en", "pa", "ps")

    def describe(self) -> dict:
        """Safe to show on the developer portal: shows whether keys are set, never the keys themselves."""
        out = {}
        for name in ("primary", "memory_manager", "compaction", "stt", "tts"):
            part = getattr(self, name)
            out[name] = {**asdict(part), "credentials": "configured" if part.configured else "missing"}
        out.update(policy=asdict(self.policy), memory=asdict(self.memory), privacy=asdict(self.privacy),
                   default_language=self.default_language, languages=list(self.languages))
        return out


def _coerce(kind, raw: str):
    if kind is bool or kind == "bool":
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    if kind is int or kind == "int":
        return int(raw)
    if kind is float or kind == "float":
        return float(raw)
    return raw


def _apply(obj, prefix: str, file_values: dict, env: dict):
    """Overlay file values, then MUNSHI_<PREFIX>_<FIELD> environment variables, onto a frozen dataclass."""
    changes = {}
    for f in fields(obj):
        if f.name in file_values:
            changes[f.name] = file_values[f.name]
        key = f"{prefix}_{f.name}".upper()
        if key in env and env[key] != "":
            changes[f.name] = _coerce(f.type if isinstance(f.type, type) else str(f.type), env[key])
    return replace(obj, **changes) if changes else obj


def load_ai_config(env: dict | None = None) -> AIConfig:
    env = dict(os.environ if env is None else env)
    file_values: dict = {}
    path = env.get("MUNSHI_AI_CONFIG")
    if path and Path(path).exists():
        file_values = json.loads(Path(path).read_text(encoding="utf-8"))
        if any(k.lower().endswith("api_key") for section in file_values.values() if isinstance(section, dict) for k in section):
            raise ValueError("Put API keys in environment variables, not in the AI config file.")
    base = AIConfig()
    primary = _apply(base.primary, "MUNSHI_LLM", file_values.get("primary", {}), env)
    # The memory manager and the compaction engine default to the primary provider and model, but each can differ.
    inherit = {"provider": primary.provider, "model": primary.model, "base_url": primary.base_url}
    manager = _apply(replace(base.memory_manager, **inherit), "MUNSHI_MEMORY_LLM", file_values.get("memory_manager", {}), env)
    compaction = _apply(replace(base.compaction, **inherit), "MUNSHI_COMPACTION_LLM", file_values.get("compaction", {}), env)
    stt = _apply(base.stt, "MUNSHI_STT", file_values.get("stt", {}), env)
    tts = _apply(base.tts, "MUNSHI_TTS", file_values.get("tts", {}), env)
    langs = env.get("MUNSHI_LANGUAGES")
    return AIConfig(
        primary=primary, memory_manager=manager, compaction=compaction, stt=stt, tts=tts,
        policy=_apply(base.policy, "MUNSHI_CONFIDENCE", file_values.get("policy", {}), env),
        memory=_apply(base.memory, "MUNSHI_MEMORY", file_values.get("memory", {}), env),
        privacy=_apply(base.privacy, "MUNSHI_PRIVACY", file_values.get("privacy", {}), env),
        default_language=env.get("MUNSHI_DEFAULT_LANGUAGE", file_values.get("default_language", base.default_language)),
        languages=tuple(langs.split(",")) if langs else tuple(file_values.get("languages", base.languages)),
    )


def token_price(model: str, env: dict | None = None) -> tuple[float, float]:
    env = os.environ if env is None else env
    override = env.get(f"MUNSHI_PRICE_{model.upper().replace('-', '_').replace('.', '_')}")
    if override:
        a, b = override.split(",")
        return float(a), float(b)
    return TOKEN_PRICES.get(model, (0.0, 0.0))


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    pin, pout = token_price(model)
    return round((input_tokens * pin + output_tokens * pout) / 1_000_000, 6)


__all__ = ["AIConfig", "ConfidencePolicy", "MemoryConfig", "ModelConfig", "PrivacyConfig", "SpeechConfig", "estimate_cost", "load_ai_config"]
