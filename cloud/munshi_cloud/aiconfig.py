"""One place for every AI, speech and privacy setting.

Nothing else in the code base names a model, a provider, an API key or a threshold.
Values come from environment variables. Optionally a JSON file named by MUNSHI_AI_CONFIG supplies them,
and environment variables still win. See `.env.example` for every variable.

    cfg = load_ai_config()
    cfg.primary.model        -> "gpt-4o-mini"
    cfg.memory_manager       -> the Instance A (supervisor) model settings
    cfg.compaction           -> the Instance B (compaction engine) model settings
    cfg.stt_for("ps")        -> the speech-to-text provider for a Pashto speaker
    cfg.tts_for("ur")        -> the text-to-speech provider and voice for Urdu
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path

# Context windows (tokens) of models we know about, for the compaction trigger.
# Override with MUNSHI_LLM_CONTEXT_WINDOW for a model that is not listed.
CONTEXT_WINDOWS = {
    "gpt-4o-mini": 128_000,
    "gpt-4o": 128_000,
    "gpt-6-luna": 1_050_000,
    "gpt-6.1-terra": 1_050_000,
    "claude-opus-5-5": 1_000_000,
    "claude-sonnet-5-5": 1_000_000,
    "claude-haiku-5-5": 200_000,
}

# What each model accepts. Unknown models get the conservative defaults. gpt-6-luna: temperature support is not
# documented by OpenAI, so it is not sent; max_completion_tokens and logprobs are unverified and kept off (see
# docs/blueprint/03_SPECIFICATIONS.md 1.4.3). Record what the live API actually accepted in the eval report.
MODEL_CAPS = {
    ("openai", "gpt-4o-mini"): {"temperature": True, "reasoning_effort": False, "logprobs": True, "max_tokens_param": "max_tokens"},
    ("openai", "gpt-4o"): {"temperature": True, "reasoning_effort": False, "logprobs": True, "max_tokens_param": "max_tokens"},
    ("openai", "gpt-6-luna"): {"temperature": False, "reasoning_effort": True, "logprobs": False, "max_tokens_param": "max_completion_tokens"},
    ("openai", "gpt-6.1-terra"): {"temperature": False, "reasoning_effort": True, "logprobs": False, "max_tokens_param": "max_completion_tokens"},
}
DEFAULT_CAPS = {"temperature": True, "reasoning_effort": False, "logprobs": False, "max_tokens_param": "max_tokens"}

# USD per 1M tokens (input, output), for cost estimates on the developer portal only. Estimates from the providers'
# pricing pages (13 Nov 2026). Override with MUNSHI_PRICE_<MODEL>="in,out".
TOKEN_PRICES = {"gpt-4o-mini": (0.15, 0.60), "gpt-4o": (2.50, 10.00), "gpt-6-luna": (0.10, 0.50), "gpt-6.1-terra": (1.00, 5.00)}
# Speech: USD per hour of audio (STT) and per 1M characters (TTS). xAI figures are from docs.x.ai/developers/pricing.
SPEECH_PRICES = {"xai:stt": 0.10, "xai:tts": 15.00, "azure:tts": 16.00, "azure:stt": 1.00,
                 "openai:tts": 15.00, "openai:stt": 0.36, "groq:stt": 0.04, "munshi-cloud:stt": 0.0, "munshi-cloud:tts": 0.0}

# munshi-cloud is a shop computer reaching the model through the Munshi cloud's AI proxy: its "key" is the shop's
# enrolled agent token, set in the process from the hub's link file (hub/cloudlink.py), never a provider API key.
PROVIDER_KEY_ENV = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "xai": "XAI_API_KEY", "azure": "AZURE_SPEECH_KEY",
                    "munshi-cloud": "MUNSHI_CLOUD_AGENT_TOKEN",
                    "groq": "GROQ_API_KEY"}


def model_caps(provider: str, model: str) -> dict:
    return MODEL_CAPS.get((provider, model), DEFAULT_CAPS)


@dataclass(frozen=True)
class ModelConfig:
    provider: str = "openai"
    model: str = "gpt-4o-mini"
    temperature: float = 0.2
    max_output_tokens: int = 800
    reasoning_effort: str = "none"   # only sent to models whose caps allow it
    timeout_s: float = 30.0
    max_retries: int = 2
    base_url: str = ""               # empty = the provider's public endpoint
    context_window: int = 0          # 0 = look up CONTEXT_WINDOWS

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

    @property
    def caps(self) -> dict:
        return model_caps(self.provider, self.model)


@dataclass(frozen=True)
class SpeechConfig:
    provider: str = "xai"       # xai | groq | openai | azure | munshi-cloud (a shop computer, through the Munshi server) | browser (browser = the app's built-in Web Speech fallback)
    model: str = ""             # STT: grok-voice-transcribe-2.0 / whisper-large-v3-turbo / gpt-transcribe. TTS: xAI takes no model id
    voice: str = ""             # TTS voice id: xAI eve|ara|rex..., Azure ur-PK-UzmaNeural...
    language: str = "ur"        # default language hint
    rate: float = 1.0           # TTS speed multiplier
    audio_format: str = "mp3"   # TTS output codec
    timeout_s: float = 30.0
    region: str = ""            # Azure only
    routes: str = ""            # TTS only: "en:xai:eve,ur:azure,ps:azure" (language:provider[:voice])

    @property
    def api_key(self) -> str:
        return os.environ.get(PROVIDER_KEY_ENV.get(self.provider, ""), "")

    @property
    def configured(self) -> bool:
        if self.provider == "browser" or not self.api_key:
            return False
        return bool(self.region) if self.provider == "azure" else True


@dataclass(frozen=True)
class ConfidencePolicy:
    """Below any threshold, Munshi asks the user to confirm instead of acting.

    The STT figure is the provider's own (mean word confidence). The language and interpretation figures are the
    model's self-reported estimates blended with deterministic checks. None of them is a calibrated probability,
    so the thresholds are tuned from the evaluation set and from user corrections, not read as odds.
    """
    stt_min: float = 0.70
    language_min: float = 0.60
    interpretation_min: float = 0.65
    translation_min: float = 0.60
    always_confirm_writes: bool = True   # entries (sales, payments) are always read back before saving


@dataclass(frozen=True)
class MemoryConfig:
    compaction_threshold: float = 0.60   # fraction of the primary model's context window
    compaction_max_tokens: int = 8_000   # absolute cap; compaction triggers at min(threshold x window, cap). 0 = no cap
    keep_recent_messages: int = 6        # never compacted, so the latest turns stay verbatim
    context_budget_tokens: int = 1_200   # memory package attached to each primary-model call
    manager_every_n_turns: int = 8       # the supervisor also runs on explicit signals and feedback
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
    compaction: ModelConfig = ModelConfig(temperature=0.0, max_output_tokens=1_500, timeout_s=60.0, reasoning_effort="low")
    stt: SpeechConfig = SpeechConfig(model="grok-voice-transcribe-2.0")
    tts: SpeechConfig = SpeechConfig(voice="eve")
    policy: ConfidencePolicy = ConfidencePolicy()
    memory: MemoryConfig = MemoryConfig()
    privacy: PrivacyConfig = PrivacyConfig()
    default_language: str = "ur"
    languages: tuple[str, ...] = ("ur", "en", "pa", "ps")

    # ---------- Speech routing (docs/blueprint/02 ADR-10) ----------
    def tts_for(self, language: str) -> SpeechConfig:
        """The text-to-speech provider and voice for a language. A route "ur:azure" sends Urdu to Azure with that
        provider's default voice for the language; "en:xai:eve" also pins the voice."""
        for route in filter(None, (r.strip() for r in self.tts.routes.split(","))):
            parts = route.split(":")
            if parts[0] != language or len(parts) < 2:
                continue
            provider, voice = parts[1], (parts[2] if len(parts) > 2 else "")
            if provider == self.tts.provider:
                return replace(self.tts, voice=voice or self.tts.voice)
            return replace(self.tts, provider=provider, voice=voice, model="", region=self.tts.region)
        return self.tts

    def stt_for(self, language: str | None) -> SpeechConfig:
        """xAI by default. Pashto and Punjabi speakers go to Azure when it is configured, since xAI does not list them."""
        if language in {"ps", "pa"} and self.stt.provider != "azure":
            azure = replace(self.stt, provider="azure", model="", region=self.stt.region or self.tts.region)
            if azure.configured:
                return azure
        return self.stt

    def describe(self) -> dict:
        """Safe to show on the developer portal: shows whether keys are set, never the keys themselves."""
        out = {}
        for name in ("primary", "memory_manager", "compaction", "stt", "tts"):
            part = getattr(self, name)
            out[name] = {**asdict(part), "credentials": "configured" if part.configured else "missing"}
        out.update(policy=asdict(self.policy), memory=asdict(self.memory), privacy=asdict(self.privacy),
                   default_language=self.default_language, languages=list(self.languages))
        return out


def _looks_like_secret_name(name: str) -> bool:
    name = name.lower()
    return name.endswith(("api_key", "_key", "_secret", "_password")) or name in {"key", "secret", "password", "token", "access_token", "auth_token"}


def _coerce(kind: str, raw: str):
    raw = raw.strip()
    if kind == "bool":
        return raw.lower() in {"1", "true", "yes", "on"}
    if kind == "int":
        return int(raw)
    if kind == "float":
        return float(raw)
    return raw


def _apply(obj, prefix: str, file_values: dict, env) -> object:
    """Overlay file values, then PREFIX_<FIELD> environment variables, onto a frozen dataclass."""
    changes = {}
    for f in fields(obj):
        if f.name in file_values:
            changes[f.name] = _coerce(str(f.type), str(file_values[f.name])) if not isinstance(file_values[f.name], (int, float, bool)) else file_values[f.name]
        key = f"{prefix}_{f.name}".upper()
        if env.get(key, "") != "":
            changes[f.name] = _coerce(str(f.type), env[key])
    return replace(obj, **changes) if changes else obj


def load_ai_config(env=None) -> AIConfig:
    env = os.environ if env is None else env
    file_values: dict = {}
    path = env.get("MUNSHI_AI_CONFIG")
    if path and Path(path).exists():
        file_values = json.loads(Path(path).read_text(encoding="utf-8"))
        for section in file_values.values():
            if isinstance(section, dict) and any(_looks_like_secret_name(k) for k in section):
                raise ValueError("Put API keys in environment variables, not in the AI config file.")
    base = AIConfig()
    primary = _apply(base.primary, "MUNSHI_LLM", file_values.get("primary", {}), env)
    # The memory manager and the compaction engine default to the primary provider and model, but each can differ.
    inherit = {"provider": primary.provider, "model": primary.model, "base_url": primary.base_url}
    manager = _apply(replace(base.memory_manager, **inherit), "MUNSHI_MEMORY_LLM", file_values.get("memory_manager", {}), env)
    compaction = _apply(replace(base.compaction, **inherit), "MUNSHI_COMPACTION_LLM", file_values.get("compaction", {}), env)
    langs = env.get("MUNSHI_LANGUAGES")
    return AIConfig(
        primary=primary, memory_manager=manager, compaction=compaction,
        stt=_apply(base.stt, "MUNSHI_STT", file_values.get("stt", {}), env),
        tts=_apply(base.tts, "MUNSHI_TTS", file_values.get("tts", {}), env),
        policy=_apply(base.policy, "MUNSHI_CONFIDENCE", file_values.get("policy", {}), env),
        memory=_apply(base.memory, "MUNSHI_MEMORY", file_values.get("memory", {}), env),
        privacy=_apply(base.privacy, "MUNSHI_PRIVACY", file_values.get("privacy", {}), env),
        default_language=env.get("MUNSHI_DEFAULT_LANGUAGE", file_values.get("default_language", base.default_language)),
        languages=tuple(x.strip() for x in langs.split(",")) if langs else tuple(file_values.get("languages", base.languages)),
    )


def token_price(model: str, env=None) -> tuple[float, float]:
    env = os.environ if env is None else env
    override = env.get(f"MUNSHI_PRICE_{model.upper().replace('-', '_').replace('.', '_')}")
    if override:
        a, b = override.split(",")
        return float(a), float(b)
    return TOKEN_PRICES.get(model, (0.0, 0.0))


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    pin, pout = token_price(model)
    return round((input_tokens * pin + output_tokens * pout) / 1_000_000, 6)


def for_shop_computer(config: AIConfig) -> AIConfig:
    """A shop computer's configuration: every model the assistant uses is reached through the Munshi cloud's AI proxy.

    No provider key is ever needed or read on the shop's PC. The cloud chooses the real model and the token limit,
    and counts the call against the shop's monthly allowance; until the computer is linked to a Munshi account, the
    models report themselves as not configured and the assistant says so instead of failing."""
    from dataclasses import replace

    def through_cloud(model: ModelConfig) -> ModelConfig:
        return replace(model, provider="munshi-cloud", model="munshi-cloud", base_url="")

    return replace(config, primary=through_cloud(config.primary), memory_manager=through_cloud(config.memory_manager),
                   compaction=through_cloud(config.compaction), tts=replace(config.tts, provider="munshi-cloud", routes=""),
                   stt=replace(config.stt, provider="munshi-cloud", model="", region=""))
