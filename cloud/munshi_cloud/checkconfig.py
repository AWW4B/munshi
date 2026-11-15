"""`python -m munshi_cloud check-config`: what is configured, and does each configured provider accept its credentials?

Prints a table of components with "configured" or "missing", never a key. For every provider that has credentials it makes one cheap
authenticated read-only call (listing a model or voices; no tokens are generated and nothing is billed beyond a lookup). Exit code 1
means a provider that IS configured rejected the call; missing providers are reported, not failures, because features degrade
gracefully without them.
"""

from __future__ import annotations

import asyncio
import os

import aiohttp

from .aiconfig import AIConfig, load_ai_config
from .logsafe import scrub_secrets
from .messaging import build_provider


async def _get(session: aiohttp.ClientSession, url: str, headers: dict) -> tuple[int, str]:
    try:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            return resp.status, (await resp.text())[:200]
    except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
        return 0, type(exc).__name__


async def check(config: AIConfig, session_factory=aiohttp.ClientSession) -> list[dict]:
    rows: list[dict] = []

    def row(component: str, provider: str, state: str, detail: str = "") -> None:
        rows.append({"component": component, "provider": provider, "state": state, "detail": scrub_secrets(detail)})

    async with session_factory() as session:
        for name, cfg in (("primary model", config.primary), ("memory supervisor", config.memory_manager), ("compaction engine", config.compaction)):
            label = f"{cfg.provider}:{cfg.model}"
            if not cfg.configured:
                row(name, label, "missing", f"set the API key for {cfg.provider}")
            elif cfg.provider == "openai":
                status, body = await _get(session, (cfg.base_url or "https://api.openai.com/v1").rstrip("/") + f"/models/{cfg.model}", {"Authorization": f"Bearer {cfg.api_key}"})
                row(name, label, "ok" if status == 200 else "FAILED", "model reachable" if status == 200 else f"HTTP {status}: {body}")
            elif cfg.provider == "anthropic":
                status, body = await _get(session, (cfg.base_url or "https://api.anthropic.com").rstrip("/") + "/v1/models", {"x-api-key": cfg.api_key, "anthropic-version": "2023-06-01"})
                row(name, label, "ok" if status == 200 else "FAILED", "credentials accepted" if status == 200 else f"HTTP {status}: {body}")
        providers_seen: set[str] = set()
        for kind, cfg in (("speech to text", config.stt), ("text to speech", config.tts)):
            variants = [cfg] + ([config.tts_for(lang) for lang in config.languages] if kind == "text to speech" else [config.stt_for("ps")])
            for variant in variants:
                key = (kind, variant.provider)
                if key in providers_seen:
                    continue
                providers_seen.add(key)
                if not variant.configured:
                    row(kind, variant.provider, "missing", "set its API key" + (" and region" if variant.provider == "azure" else ""))
                elif variant.provider == "xai":
                    status, body = await _get(session, "https://api.x.ai/v1/tts/voices", {"Authorization": f"Bearer {variant.api_key}"})
                    row(kind, "xai", "ok" if status == 200 else "FAILED", "voices listed" if status == 200 else f"HTTP {status}: {body}")
                elif variant.provider == "groq":
                    model = variant.model or "whisper-large-v3-turbo"
                    status, body = await _get(session, f"https://api.groq.com/openai/v1/models/{model}", {"Authorization": f"Bearer {variant.api_key}"})
                    row(kind, "groq", "ok" if status == 200 else "FAILED", "model reachable" if status == 200 else f"HTTP {status}: {body}")
                elif variant.provider == "azure":
                    status, body = await _get(session, f"https://{variant.region}.tts.speech.microsoft.com/cognitiveservices/voices/list", {"Ocp-Apim-Subscription-Key": variant.api_key})
                    row(kind, "azure", "ok" if status == 200 else "FAILED", "voices listed" if status == 200 else f"HTTP {status}: {body}")
                else:
                    row(kind, variant.provider, "configured", "not verified (no cheap check for this provider)")
    messaging = build_provider()
    if messaging.name == "none":
        row("WhatsApp", "none", "missing", "set MUNSHI_WHATSAPP_PROVIDER and its credentials")
    else:
        ok, message = await messaging.validate()
        row("WhatsApp", messaging.name, "ok" if ok else ("missing" if messaging.missing() else "FAILED"), message)
    return rows


def run() -> int:
    config = load_ai_config()
    rows = asyncio.run(check(config))
    width = max(len(r["component"]) for r in rows)
    for r in rows:
        print(f"{r['component']:<{width}}  {r['provider']:<28}  {r['state']:<8}  {r['detail']}")
    print()
    print(f"languages: {', '.join(config.languages)}   default: {config.default_language}   compaction at {config.memory.compaction_threshold:.0%} "
          f"of the window (cap {config.memory.compaction_max_tokens or 'none'} tokens)   log content: {config.privacy.log_content}")
    print(f"sample data allowed: {os.environ.get('MUNSHI_ALLOW_SAMPLE_DATA', 'false')}")
    return 1 if any(r["state"] == "FAILED" for r in rows) else 0
