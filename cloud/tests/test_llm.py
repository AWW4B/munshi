import json
import logging

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from munshi_cloud.aiconfig import ModelConfig
from munshi_cloud.llm import LLMClient, LLMNotConfigured, LLMRejected, LLMUnavailable, Trace, estimate_tokens
from munshi_cloud.logsafe import SecretFilter, scrub_secrets


def sse(*chunks) -> web.StreamResponse | str:
    return "".join(f"data: {json.dumps(c) if not isinstance(c, str) else c}\n\n" for c in chunks)


def content(text, finish=None, logprobs=None):
    choice = {"delta": {"content": text}, "finish_reason": finish}
    if logprobs:
        choice["logprobs"] = {"content": logprobs}
    return {"choices": [choice]}


class Fake:
    """A fake OpenAI chat-completions endpoint that records requests and replays scripted responses."""

    def __init__(self, *responses):
        self.responses, self.requests, self.headers = list(responses), [], []

    async def handle(self, request: web.Request):
        self.requests.append(await request.json())
        self.headers.append(dict(request.headers))
        status, body, extra = self.responses.pop(0) if self.responses else (200, sse(content("ok"), "[DONE]"), {})
        return web.Response(status=status, text=body, headers=extra, content_type="text/event-stream" if status == 200 else "application/json")


@pytest.fixture
async def serve(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real-key-123456")
    servers = []

    async def start(fake: Fake, **config) -> LLMClient:
        app = web.Application()
        app.router.add_post("/v1/chat/completions", fake.handle)
        server = TestServer(app)
        await server.start_server()
        servers.append(server)
        cfg = ModelConfig(base_url=str(server.make_url("/v1")), **config)
        client = LLMClient(cfg, "interpreter")
        client.backoff_s = 0
        return client

    yield start
    for s in servers:
        await s.close()


USAGE = {"choices": [], "usage": {"prompt_tokens": 120, "completion_tokens": 30, "prompt_tokens_details": {"cached_tokens": 64}}}


async def test_streams_text_measures_ttft_and_reads_usage(serve):
    fake = Fake((200, sse(content('{"a":'), content("1}", "stop"), USAGE, "[DONE]"), {}))
    client = await serve(fake)
    trace = Trace()
    result = await client.complete([{"role": "user", "content": "hi"}], system="be brief", trace=trace)
    assert result.text == '{"a":1}' and result.json() == {"a": 1}
    assert (result.input_tokens, result.output_tokens, result.cached_tokens) == (120, 30, 64)
    assert result.ttft_ms is not None and result.total_ms >= result.ttft_ms
    request = fake.requests[0]
    assert request["model"] == "gpt-4o-mini" and request["stream"] is True and request["stream_options"] == {"include_usage": True}
    assert request["messages"][0] == {"role": "system", "content": "be brief"} and request["temperature"] == 0.2 and request["max_tokens"] == 800
    assert fake.headers[0]["Authorization"] == "Bearer sk-test-not-real-key-123456"
    assert trace.calls[0].component == "interpreter" and trace.calls[0].input_tokens == 120 and trace.calls[0].cost_usd > 0


async def test_rate_limit_is_retried_with_retry_after_and_counted(serve):
    fake = Fake((429, json.dumps({"error": {"message": "slow down"}}), {"retry-after": "0"}), (200, sse(content("done", "stop"), USAGE, "[DONE]"), {}))
    client = await serve(fake)
    trace = Trace()
    result = await client.complete([{"role": "user", "content": "x"}], trace=trace)
    assert result.text == "done" and result.retries == 1 and trace.calls[0].retries == 1 and len(fake.requests) == 2


async def test_server_errors_exhaust_retries_into_unavailable(serve):
    fake = Fake(*[(503, json.dumps({"error": {"message": "down"}}), {})] * 3)
    client = await serve(fake, max_retries=2)
    trace = Trace()
    with pytest.raises(LLMUnavailable):
        await client.complete([{"role": "user", "content": "x"}], trace=trace)
    assert len(fake.requests) == 3 and trace.calls[-1].status == "error" and trace.calls[-1].retries == 2


async def test_bad_request_is_not_retried(serve):
    fake = Fake((400, json.dumps({"error": {"message": "bad schema"}}), {}))
    client = await serve(fake)
    with pytest.raises(LLMRejected, match="bad schema"):
        await client.complete([{"role": "user", "content": "x"}])
    assert len(fake.requests) == 1


async def test_refusal_delta_is_rejected(serve):
    fake = Fake((200, sse({"choices": [{"delta": {"refusal": "I can't help with that."}}]}, "[DONE]"), {}))
    client = await serve(fake)
    with pytest.raises(LLMRejected, match="refused"):
        await client.complete([{"role": "user", "content": "x"}])


async def test_malformed_stream_chunk_is_retried(serve):
    fake = Fake((200, "data: {not json\n\n", {}), (200, sse(content("fine", "stop"), "[DONE]"), {}))
    client = await serve(fake)
    assert (await client.complete([{"role": "user", "content": "x"}])).text == "fine"


async def test_missing_key_raises_without_calling_the_server(serve, monkeypatch):
    fake = Fake()
    client = await serve(fake)
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(LLMNotConfigured):
        await client.complete([{"role": "user", "content": "x"}])
    assert fake.requests == []


async def test_capabilities_shape_the_request(serve):
    fake = Fake()
    luna = await serve(fake, model="gpt-6-luna", reasoning_effort="none")
    await luna.complete([{"role": "user", "content": "x"}], max_tokens=300)
    body = fake.requests[0]
    assert "temperature" not in body and "max_tokens" not in body
    assert body["max_completion_tokens"] == 300 and body["reasoning_effort"] == "none"

    fake2 = Fake()
    mini = await serve(fake2, model="gpt-4o-mini", reasoning_effort="high")
    await mini.complete([{"role": "user", "content": "x"}])
    body = fake2.requests[0]
    assert "reasoning_effort" not in body and body["temperature"] == 0.2 and body["max_tokens"] == 800


async def test_structured_output_schema_is_sent_strict(serve):
    fake = Fake()
    client = await serve(fake)
    schema = {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"], "additionalProperties": False}
    await client.complete([{"role": "user", "content": "x"}], json_schema=schema, schema_name="thing")
    assert fake.requests[0]["response_format"] == {"type": "json_schema", "json_schema": {"name": "thing", "schema": schema, "strict": True}}


async def test_logprobs_give_a_measured_field_probability(serve):
    lp = [{"token": '{"intent":"', "logprob": -0.001}, {"token": "query", "logprob": -0.1}, {"token": '"}', "logprob": 0.0}]
    fake = Fake((200, sse(content('{"intent":"', logprobs=lp[:1]), content("query", logprobs=lp[1:2]), content('"}', "stop", lp[2:]), "[DONE]"), {}))
    client = await serve(fake)
    result = await client.complete([{"role": "user", "content": "x"}], want_logprobs=True)
    assert fake.requests[0]["logprobs"] is True
    probability = result.field_probability("intent")
    assert probability == pytest.approx(0.9048, abs=1e-3)   # exp(-0.1): only the value token counts, not the key
    assert result.field_probability("missing") is None


async def test_logprobs_rejected_by_the_model_are_dropped_and_retried(serve):
    fake = Fake((400, json.dumps({"error": {"message": "logprobs is not supported with this schema"}}), {}), (200, sse(content("ok", "stop"), "[DONE]"), {}))
    client = await serve(fake)
    assert (await client.complete([{"role": "user", "content": "x"}], want_logprobs=True)).text == "ok"
    assert "logprobs" in fake.requests[0] and "logprobs" not in fake.requests[1]


def test_unknown_provider_is_rejected():
    with pytest.raises(ValueError):
        LLMClient(ModelConfig(provider="mystery"), "x")


def test_token_estimate_weights_non_latin_script_more():
    assert estimate_tokens("") == 0
    english = estimate_tokens("how much did I sell today")
    urdu = estimate_tokens("آج میں نے کتنی بکری کی")
    assert english > 0 and urdu > len("آج میں نے کتنی بکری کی") / 4


def test_secrets_are_scrubbed_from_text_and_log_records(caplog):
    assert "sk-abcdefghijklmnop" not in scrub_secrets("key sk-abcdefghijklmnop leaked")
    assert scrub_secrets("Authorization: Bearer abcdef1234567890xyz") == "Authorization: Bearer [secret]"
    assert "hunter2hunter2" not in scrub_secrets("password=hunter2hunter2")
    logger = logging.getLogger("munshi.test.secret")
    handler = logging.Handler()
    seen = []
    handler.emit = lambda record: seen.append(record.getMessage())
    handler.addFilter(SecretFilter())
    logger.addHandler(handler)
    logger.warning("call failed with token %s", "xai-0123456789abcdefghij")
    logger.removeHandler(handler)
    assert seen and "xai-0123456789" not in seen[0]
