"""Provider-independent chat model client.

Every model call in the cloud goes through `LLMClient.complete`. Providers are thin adapters over plain HTTPS
(aiohttp, already a dependency), so switching provider is a configuration change:

    MUNSHI_LLM_PROVIDER=openai  MUNSHI_LLM_MODEL=gpt-4o-mini   (needs OPENAI_API_KEY)
    MUNSHI_LLM_PROVIDER=anthropic MUNSHI_LLM_MODEL=claude-haiku-5-5 (needs ANTHROPIC_API_KEY)

Calls stream, so time-to-first-token is measured, and the token usage the provider reports is returned.
Every call can be attached to a `Trace`, which the request log stores (see telemetry.py).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field

import aiohttp

from .aiconfig import ModelConfig, estimate_cost

log = logging.getLogger("munshi.llm")

RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}


class LLMError(Exception):
    pass


class LLMNotConfigured(LLMError):
    """No credentials for the configured provider. Callers degrade gracefully (catalogue-only answers)."""


class LLMUnavailable(LLMError):
    """The provider failed after retries (network, rate limit, outage)."""


class LLMRejected(LLMError):
    """The provider refused the request (bad request, auth, policy). Not retried."""


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    component: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    ttft_ms: int | None = None
    total_ms: int = 0
    retries: int = 0
    finish_reason: str = ""

    @property
    def cost_usd(self) -> float:
        return estimate_cost(self.model, self.input_tokens, self.output_tokens)

    def json(self) -> dict:
        """Parse a structured-output reply. Raises LLMError if the model did not return a JSON object."""
        try:
            value = json.loads(self.text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Model returned invalid JSON: {exc}") from exc
        if not isinstance(value, dict):
            raise LLMError("Model returned JSON that is not an object.")
        return value


@dataclass
class CallRecord:
    component: str
    provider: str
    model: str
    status: str
    input_tokens: int = 0
    output_tokens: int = 0
    ttft_ms: int | None = None
    total_ms: int = 0
    retries: int = 0
    cost_usd: float = 0.0
    error: str = ""
    units: float = 0.0   # speech: audio seconds (STT) or characters (TTS)


@dataclass
class Trace:
    """Collects every model and speech call made while serving one user request."""
    calls: list[CallRecord] = field(default_factory=list)
    timings: dict[str, int] = field(default_factory=dict)

    def add(self, record: CallRecord) -> None:
        self.calls.append(record)

    def add_result(self, r: LLMResult) -> None:
        self.add(CallRecord(r.component, r.provider, r.model, "ok", r.input_tokens, r.output_tokens, r.ttft_ms, r.total_ms, r.retries, r.cost_usd))

    def time(self, name: str, ms: int) -> None:
        self.timings[name] = self.timings.get(name, 0) + ms

    def tokens(self, component: str | None = None) -> tuple[int, int]:
        chosen = [c for c in self.calls if component is None or c.component == component]
        return sum(c.input_tokens for c in chosen), sum(c.output_tokens for c in chosen)


class LLMClient:
    """One configured model instance. The primary assistant, the memory manager and the compaction engine
    each get their own client, so they can use different models and are logged separately."""

    def __init__(self, config: ModelConfig, component: str, session_factory=None):
        self.config = config
        self.component = component
        self._session_factory = session_factory or aiohttp.ClientSession
        self._adapter = {"openai": _openai, "anthropic": _anthropic}.get(config.provider)
        if self._adapter is None:
            raise ValueError(f"Unknown LLM provider {config.provider!r}. Use openai or anthropic.")

    @property
    def enabled(self) -> bool:
        return self.config.configured

    @property
    def model(self) -> str:
        return self.config.model

    async def complete(self, messages: list[dict], *, system: str = "", json_schema: dict | None = None, schema_name: str = "reply",
                       max_tokens: int | None = None, temperature: float | None = None, trace: Trace | None = None) -> LLMResult:
        if not self.enabled:
            raise LLMNotConfigured(f"{self.component}: set the API key for provider {self.config.provider}.")
        cfg = self.config
        attempt, started = 0, time.perf_counter()
        while True:
            try:
                result = await self._adapter(self, messages, system, json_schema, schema_name, max_tokens or cfg.max_output_tokens,
                                             cfg.temperature if temperature is None else temperature)
                result.retries = attempt
                result.total_ms = int((time.perf_counter() - started) * 1000)
                if trace is not None:
                    trace.add_result(result)
                return result
            except _Retryable as exc:
                if attempt >= cfg.max_retries:
                    self._fail(trace, attempt, started, str(exc))
                    raise LLMUnavailable(str(exc)) from exc
                await asyncio.sleep(min(8.0, 0.5 * 2**attempt) if exc.retry_after is None else min(20.0, exc.retry_after))
                attempt += 1
            except LLMRejected as exc:
                self._fail(trace, attempt, started, str(exc))
                raise

    def _fail(self, trace: Trace | None, attempt: int, started: float, error: str) -> None:
        log.warning("%s call failed after %d retries: %s", self.component, attempt, error[:200])
        if trace is not None:
            trace.add(CallRecord(self.component, self.config.provider, self.config.model, "error", retries=attempt,
                                 total_ms=int((time.perf_counter() - started) * 1000), error=error[:300]))


class _Retryable(Exception):
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


def _raise_for(status: int, body: str, headers) -> None:
    detail = body[:300]
    try:
        detail = json.loads(body).get("error", {}).get("message", detail)
    except (json.JSONDecodeError, AttributeError):
        pass
    if status in RETRY_STATUS:
        retry_after = headers.get("retry-after")
        raise _Retryable(f"HTTP {status}: {detail}", float(retry_after) if retry_after and retry_after.replace(".", "").isdigit() else None)
    raise LLMRejected(f"HTTP {status}: {detail}")


async def _openai(client: LLMClient, messages, system, json_schema, schema_name, max_tokens, temperature) -> LLMResult:
    cfg = client.config
    body = {
        "model": cfg.model,
        "messages": ([{"role": "system", "content": system}] if system else []) + messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if json_schema is not None:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": schema_name, "schema": json_schema, "strict": True}}
    url = (cfg.base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"}
    started = time.perf_counter()
    ttft, parts, usage, finish = None, [], {}, ""
    try:
        async with client._session_factory(timeout=aiohttp.ClientTimeout(total=cfg.timeout_s)) as session:
            async with session.post(url, json=body, headers=headers) as resp:
                if resp.status != 200:
                    _raise_for(resp.status, await resp.text(), resp.headers)
                async for raw in resp.content:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    if chunk.get("usage"):
                        usage = chunk["usage"]
                    for choice in chunk.get("choices", []):
                        piece = (choice.get("delta") or {}).get("content")
                        if piece:
                            if ttft is None:
                                ttft = int((time.perf_counter() - started) * 1000)
                            parts.append(piece)
                        if choice.get("finish_reason"):
                            finish = choice["finish_reason"]
                        if (choice.get("delta") or {}).get("refusal"):
                            raise LLMRejected("The model refused the request.")
    except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
        raise _Retryable(f"{type(exc).__name__}: {exc}") from exc
    return LLMResult(
        text="".join(parts), provider="openai", model=cfg.model, component=client.component,
        input_tokens=usage.get("prompt_tokens", 0), output_tokens=usage.get("completion_tokens", 0),
        cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0), ttft_ms=ttft, finish_reason=finish,
    )


async def _anthropic(client: LLMClient, messages, system, json_schema, schema_name, max_tokens, temperature) -> LLMResult:
    """Anthropic Messages API over HTTPS, kept as an alternative primary provider."""
    cfg = client.config
    body = {"model": cfg.model, "max_tokens": max_tokens, "messages": [_anthropic_message(m) for m in messages], "stream": True}
    if system:
        body["system"] = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
    if json_schema is not None:
        body["output_config"] = {"format": {"type": "json_schema", "schema": json_schema}}
    url = (cfg.base_url or "https://api.anthropic.com").rstrip("/") + "/v1/messages"
    headers = {"x-api-key": cfg.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
    started = time.perf_counter()
    ttft, parts, usage, finish = None, [], {}, ""
    try:
        async with client._session_factory(timeout=aiohttp.ClientTimeout(total=cfg.timeout_s)) as session:
            async with session.post(url, json=body, headers=headers) as resp:
                if resp.status != 200:
                    _raise_for(resp.status, await resp.text(), resp.headers)
                async for raw in resp.content:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    event = json.loads(line[5:].strip())
                    kind = event.get("type")
                    if kind == "message_start":
                        usage.update(event["message"].get("usage", {}))
                    elif kind == "content_block_delta" and event["delta"].get("type") == "text_delta":
                        if ttft is None:
                            ttft = int((time.perf_counter() - started) * 1000)
                        parts.append(event["delta"]["text"])
                    elif kind == "message_delta":
                        usage.update(event.get("usage", {}))
                        finish = event.get("delta", {}).get("stop_reason") or finish
    except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
        raise _Retryable(f"{type(exc).__name__}: {exc}") from exc
    if finish == "refusal":
        raise LLMRejected("The model refused the request.")
    return LLMResult(
        text="".join(parts), provider="anthropic", model=cfg.model, component=client.component,
        input_tokens=usage.get("input_tokens", 0) + usage.get("cache_read_input_tokens", 0) + usage.get("cache_creation_input_tokens", 0),
        output_tokens=usage.get("output_tokens", 0), cached_tokens=usage.get("cache_read_input_tokens", 0), ttft_ms=ttft, finish_reason=finish,
    )


def _anthropic_message(message: dict) -> dict:
    """Convert OpenAI-style image parts to Anthropic image blocks; text passes through."""
    content = message["content"]
    if isinstance(content, str):
        return message
    blocks = []
    for part in content:
        if part.get("type") == "image_url":
            header, data = part["image_url"]["url"].split(",", 1)
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": header[5:].split(";")[0], "data": data}})
        else:
            blocks.append({"type": "text", "text": part.get("text", "")})
    return {"role": message["role"], "content": blocks}


def estimate_tokens(text: str) -> int:
    """Rough token count without a tokenizer dependency.

    English averages about 4 characters per token. Urdu, Punjabi (Shahmukhi) and Pashto script are less compressed
    in OpenAI's tokenizers (about 2 to 2.5 characters per token), so non-Latin characters are weighted more. Used only for
    budgeting and the compaction trigger; billing figures come from the provider's reported usage.
    """
    if not text:
        return 0
    latin = sum(1 for ch in text if ord(ch) < 0x0250)
    other = len(text) - latin
    return int(latin / 4 + other / 2.2) + 1
