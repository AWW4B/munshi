"""Provider-independent chat model client.

Every model call in the cloud goes through `LLMClient.complete`. Providers are thin adapters over plain HTTPS
(aiohttp, already a dependency), so switching provider or model is a configuration change:

    MUNSHI_LLM_PROVIDER=openai    MUNSHI_LLM_MODEL=gpt-4o-mini     (needs OPENAI_API_KEY)
    MUNSHI_LLM_PROVIDER=anthropic MUNSHI_LLM_MODEL=claude-haiku-5-5 (needs ANTHROPIC_API_KEY)

What a given model accepts (temperature, reasoning effort, logprobs, the max-token parameter name) comes from
aiconfig.MODEL_CAPS, not from code branches here. Calls stream, so time-to-first-token is measured, and the token
usage the provider reports is returned. Every call can be attached to a `Trace`, which the request log stores.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from contextvars import ContextVar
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


class LLMNotApproved(LLMRejected):
    """The Munshi server has not (or no longer) approved AI for this shop. The message is the server's own sentence."""


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    component: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    reasoning_tokens: int = 0
    ttft_ms: int | None = None
    total_ms: int = 0
    retries: int = 0
    finish_reason: str = ""
    logprobs: list = field(default_factory=list)   # [(token, logprob)] when requested and supported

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

    def field_probability(self, key: str) -> float | None:
        """A measured proxy for confidence: the probability the model assigned to the tokens of a string field's value
        (for example the chosen `intent`). None when log-probabilities were not returned or the field is not found."""
        if not self.logprobs:
            return None
        spans, pos = [], 0
        for token, logprob in self.logprobs:
            spans.append((pos, pos + len(token), logprob))
            pos += len(token)
        text = "".join(t for t, _ in self.logprobs)
        match = re.search(rf'"{re.escape(key)}"\s*:\s*"', text)
        if not match:
            return None
        start = match.end()
        end = text.find('"', start)
        if end < 0:
            return None
        covered = [lp for s, e, lp in spans if e > start and s < end]
        return round(math.exp(sum(covered)), 4) if covered else None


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
    cached_tokens: int = 0       # input tokens the provider served from its prompt cache (already counted in input_tokens)
    reasoning_tokens: int = 0    # hidden reasoning tokens (already counted in output_tokens)


@dataclass
class Trace:
    """Collects every model and speech call made while serving one user request."""
    calls: list[CallRecord] = field(default_factory=list)
    timings: dict[str, int] = field(default_factory=dict)
    # Observability (see observability.py): what was sent, what was retrieved, what was done and what memory changed for this request.
    prompts: list[dict] = field(default_factory=list)
    tool_calls: list[dict] = field(default_factory=list)
    memory_events: list[dict] = field(default_factory=list)
    context: dict | None = None
    started_at: float = field(default_factory=time.time)

    def add(self, record: CallRecord) -> None:
        self.calls.append(record)

    def add_result(self, r: LLMResult) -> None:
        self.add(CallRecord(r.component, r.provider, r.model, "ok", r.input_tokens, r.output_tokens, r.ttft_ms, r.total_ms, r.retries, r.cost_usd,
                            cached_tokens=r.cached_tokens, reasoning_tokens=r.reasoning_tokens))
        if self.prompts and self.prompts[-1].get("response") is None:
            self.prompts[-1]["response"] = r.text

    def time(self, name: str, ms: int) -> None:
        self.timings[name] = self.timings.get(name, 0) + ms

    def tokens(self, component: str | None = None) -> tuple[int, int]:
        chosen = [c for c in self.calls if component is None or c.component == component]
        return sum(c.input_tokens for c in chosen), sum(c.output_tokens for c in chosen)

    def count(self, component: str) -> int:
        return sum(1 for c in self.calls if c.component == component and c.status == "ok")


# The trace of the request being served, visible to code that has no reference to it (memory writes). Set by Assistant.handle and by the
# background memory tasks; it follows asyncio tasks that are created while it is set.
current_trace: ContextVar[Trace | None] = ContextVar("munshi_current_trace", default=None)


class _Retryable(Exception):
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class LLMClient:
    """One configured model instance. The primary assistant, the memory supervisor and the compaction engine each get
    their own client, so they can use different models and are logged as separate components."""

    backoff_s = 0.5   # tests set this to 0

    def __init__(self, config: ModelConfig, component: str, session_factory=None):
        self.config = config
        self.component = component
        self._session_factory = session_factory or aiohttp.ClientSession
        self._adapter = {"openai": _openai, "anthropic": _anthropic, "munshi-cloud": _munshi_cloud}.get(config.provider)
        if self._adapter is None:
            raise ValueError(f"Unknown LLM provider {config.provider!r}. Use openai, anthropic or munshi-cloud.")

    @property
    def enabled(self) -> bool:
        return self.config.configured

    @property
    def model(self) -> str:
        return self.config.model

    def for_component(self, component: str) -> "LLMClient":
        """The same model and credentials, logged under another component name (interpreter, composer, vision...)."""
        return LLMClient(self.config, component, self._session_factory)

    async def complete(self, messages: list[dict], *, system: str = "", json_schema: dict | None = None, schema_name: str = "reply",
                       max_tokens: int | None = None, temperature: float | None = None, want_logprobs: bool = False,
                       trace: Trace | None = None) -> LLMResult:
        if not self.enabled:
            raise LLMNotConfigured(f"{self.component}: set the API key for provider {self.config.provider}.")
        cfg = self.config
        attempt, started = 0, time.perf_counter()
        logprobs_ok = want_logprobs and cfg.caps["logprobs"]
        if trace is not None:
            trace.prompts.append({"component": self.component, "provider": cfg.provider, "model": cfg.model, "system": system, "messages": messages, "schema": schema_name if json_schema else None,
                                  "params": {"temperature": cfg.temperature if temperature is None else temperature, "max_tokens": max_tokens or cfg.max_output_tokens, "reasoning_effort": cfg.reasoning_effort}, "response": None})
        while True:
            try:
                result = await self._adapter(self, messages, system, json_schema, schema_name, max_tokens or cfg.max_output_tokens,
                                             cfg.temperature if temperature is None else temperature, logprobs_ok)
                result.retries = attempt
                result.total_ms = int((time.perf_counter() - started) * 1000)
                if trace is not None:
                    trace.add_result(result)
                return result
            except _Retryable as exc:
                if attempt >= cfg.max_retries:
                    self._fail(trace, attempt, started, str(exc))
                    raise LLMUnavailable(str(exc)) from exc
                delay = self.backoff_s * 2**attempt if exc.retry_after is None else min(20.0, exc.retry_after)
                await asyncio.sleep(min(8.0, delay))
                attempt += 1
            except LLMRejected as exc:
                if logprobs_ok and "logprob" in str(exc).lower():
                    logprobs_ok = False  # this model/endpoint combination does not allow it: ask again without
                    continue
                self._fail(trace, attempt, started, str(exc))
                raise

    def _fail(self, trace: Trace | None, attempt: int, started: float, error: str) -> None:
        log.warning("%s call failed after %d retries: %s", self.component, attempt, error[:200])
        if trace is not None:
            trace.add(CallRecord(self.component, self.config.provider, self.config.model, "error", retries=attempt,
                                 total_ms=int((time.perf_counter() - started) * 1000), error=error[:300]))


def _raise_for(status: int, body: str, headers) -> None:
    detail = body[:300]
    try:
        detail = json.loads(body).get("error", {}).get("message", detail)
    except (json.JSONDecodeError, AttributeError):
        pass
    if status in RETRY_STATUS:
        retry_after = headers.get("retry-after", "")
        raise _Retryable(f"HTTP {status}: {detail}", float(retry_after) if retry_after.replace(".", "", 1).isdigit() else None)
    raise LLMRejected(f"HTTP {status}: {detail}")


async def _openai(client: LLMClient, messages, system, json_schema, schema_name, max_tokens, temperature, want_logprobs) -> LLMResult:
    cfg, caps = client.config, client.config.caps
    body = {
        "model": cfg.model,
        "messages": ([{"role": "system", "content": system}] if system else []) + messages,
        caps["max_tokens_param"]: max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if caps["temperature"]:
        body["temperature"] = temperature
    if caps["reasoning_effort"] and cfg.reasoning_effort:
        body["reasoning_effort"] = cfg.reasoning_effort
    if want_logprobs:
        body["logprobs"] = True
    if json_schema is not None:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": schema_name, "schema": json_schema, "strict": True}}
    url = (cfg.base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"}
    started = time.perf_counter()
    ttft, parts, usage, finish, logprobs = None, [], {}, "", []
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
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError as exc:
                        raise _Retryable(f"malformed stream chunk: {exc}") from exc
                    if chunk.get("usage"):
                        usage = chunk["usage"]
                    for choice in chunk.get("choices", []):
                        delta = choice.get("delta") or {}
                        if delta.get("refusal"):
                            raise LLMRejected("The model refused the request.")
                        if delta.get("content"):
                            if ttft is None:
                                ttft = int((time.perf_counter() - started) * 1000)
                            parts.append(delta["content"])
                        for item in ((choice.get("logprobs") or {}).get("content") or []):
                            logprobs.append((item.get("token", ""), item.get("logprob", 0.0)))
                        if choice.get("finish_reason"):
                            finish = choice["finish_reason"]
    except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
        raise _Retryable(f"{type(exc).__name__}: {exc}") from exc
    return LLMResult(
        text="".join(parts), provider="openai", model=cfg.model, component=client.component,
        input_tokens=usage.get("prompt_tokens", 0), output_tokens=usage.get("completion_tokens", 0),
        cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
        reasoning_tokens=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0), ttft_ms=ttft, finish_reason=finish, logprobs=logprobs,
    )


async def _munshi_cloud(client: LLMClient, messages, system, json_schema, schema_name, max_tokens, temperature, want_logprobs) -> LLMResult:
    """The shop computer's model calls, made by the Munshi cloud (agentproxy.py) with the server's key.

    The shop holds no API key. It holds an agent token, enrolled with a one-time code, and the cloud decides the model,
    the token limit and the monthly allowance. Its address and token are read from the process environment at call
    time (MUNSHI_CLOUD_URL, MUNSHI_CLOUD_AGENT_ID, MUNSHI_CLOUD_AGENT_TOKEN), which the hub sets from its link file.
    """
    import os

    base = os.environ.get("MUNSHI_CLOUD_URL", "").rstrip("/")
    agent_id = os.environ.get("MUNSHI_CLOUD_AGENT_ID", "")
    token = client.config.api_key
    if not (base and agent_id and token):
        raise LLMNotConfigured(f"{client.component}: this shop computer is not linked to a Munshi account yet.")
    body = {"messages": messages, "system": system, "temperature": temperature, "schema_name": schema_name,
            "max_tokens": min(max_tokens, 1500)}
    if json_schema is not None:
        body["json_schema"] = json_schema
    headers = {"Authorization": f"Bearer {token}", "X-Munshi-Agent": agent_id, "Content-Type": "application/json"}
    started = time.perf_counter()
    try:
        async with client._session_factory(timeout=aiohttp.ClientTimeout(total=client.config.timeout_s + 15)) as session:
            async with session.post(base + "/api/agent/chat", json=body, headers=headers) as resp:
                text = await resp.text()
                if resp.status == 403:
                    try:
                        refusal = json.loads(text)
                    except ValueError:
                        refusal = {}
                    if refusal.get("code") in ("ai_not_approved", "feature_disabled"):
                        raise LLMNotApproved(str(refusal.get("error") or "The AI assistant needs approval from Munshi."))
                if resp.status in (401, 403):
                    raise LLMRejected("This shop computer's link to Munshi is not valid. Link it again from the desktop app.")
                if resp.status == 402:
                    raise LLMRejected("This month's AI allowance for your plan is used up.")
                if resp.status == 429 or resp.status >= 500:
                    raise _Retryable(f"Munshi cloud returned {resp.status}", _retry_after(resp.headers))
                if resp.status != 200:
                    raise LLMRejected(f"Munshi cloud refused the request ({resp.status}).")
                data = json.loads(text)
    except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
        raise _Retryable(f"{type(exc).__name__}: {exc}") from exc
    usage = data.get("usage") or {}
    return LLMResult(text=data.get("content") or "", provider="munshi-cloud", model=str(data.get("model") or "munshi-cloud"),
                     component=client.component, input_tokens=int(usage.get("input_tokens") or 0),
                     output_tokens=int(usage.get("output_tokens") or 0),
                     ttft_ms=int((time.perf_counter() - started) * 1000), finish_reason="stop")


def _retry_after(headers) -> float | None:
    try:
        return float(headers.get("Retry-After")) if headers.get("Retry-After") else None
    except ValueError:
        return None


async def _anthropic(client: LLMClient, messages, system, json_schema, schema_name, max_tokens, temperature, want_logprobs) -> LLMResult:
    """Anthropic Messages API over HTTPS, kept as an alternative provider."""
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
                    try:
                        event = json.loads(line[5:].strip())
                    except json.JSONDecodeError as exc:
                        raise _Retryable(f"malformed stream chunk: {exc}") from exc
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

    English averages about 4 characters per token. Urdu, Punjabi (Shahmukhi) and Pashto script are less compressed in
    OpenAI's tokenizers (about 2 to 2.5 characters per token), so non-Latin characters are weighted more. Used only for
    budgeting and the compaction trigger; billing figures come from the provider's reported usage.
    """
    if not text:
        return 0
    latin = sum(1 for ch in text if ord(ch) < 0x0250)
    other = len(text) - latin
    return int(latin / 4 + other / 2.2) + 1
