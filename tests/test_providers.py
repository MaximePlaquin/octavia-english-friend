"""Adapters, tested offline.

OpenAI-compatible: httpx.MockTransport. Anthropic: pure mapping functions.
"""

import json
from types import SimpleNamespace

import httpx
import pytest

from octavia.llm.errors import LLMBadRequest, LLMRateLimited, LLMTimeout
from octavia.llm.providers import anthropic as anth
from octavia.llm.providers.openai_compat import OpenAICompatProvider, build_body
from octavia.llm.retry import with_retries
from octavia.llm.types import ChatMessage, ChatRequest, ModelSpec

REQ = ChatRequest("PERSONA", (ChatMessage("user", "hi"),), 100, system_volatile="today")
OAI = ModelSpec("g", "openai", "gpt-x", 2.0, 10.0)
CLAUDE = ModelSpec(
    "s",
    "anthropic",
    "claude-sonnet-5-5",
    2.0,
    10.0,
    params={"thinking": {"type": "between_tools"}, "custom": 1},
)

OK_BODY = {
    "model": "gpt-x-2026",
    "choices": [{"message": {"content": "Hey!"}, "finish_reason": "stop"}],
    "usage": {
        "prompt_tokens": 120,
        "completion_tokens": 7,
        "prompt_tokens_details": {"cached_tokens": 100},
    },
}


def _provider(handler) -> OpenAICompatProvider:
    return OpenAICompatProvider(
        "openai", "https://api.example/v1", "k", transport=httpx.MockTransport(handler)
    )


async def _no_sleep(_: float) -> None:
    return None


# --- OpenAI-compatible -----------------------------------------------------
def test_build_body_puts_stable_system_first() -> None:
    body = build_body(
        REQ,
        ModelSpec(
            "g", "openai", "gpt-x", 1, 1, params={"max_tokens_field": "max_completion_tokens"}
        ),
    )
    assert body["messages"][0] == {"role": "system", "content": "PERSONA\n\ntoday"}
    assert body["max_completion_tokens"] == 100 and "max_tokens" not in body
    assert "max_tokens_field" not in body


async def test_openai_compat_parses_and_normalises_usage() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=OK_BODY, headers={"x-request-id": "r1"})

    resp = await _provider(handler).complete(REQ, OAI)
    assert seen["auth"] == "Bearer k" and seen["body"]["model"] == "gpt-x"
    assert resp.text == "Hey!" and resp.stop_reason == "end" and resp.request_id == "r1"
    # prompt_tokens includes cached tokens → uncached = 120 - 100
    assert (resp.usage.input_tokens, resp.usage.cache_read_tokens) == (20, 100)


async def test_openai_compat_passes_per_request_timeout() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["timeout"] = request.extensions["timeout"]
        return httpx.Response(200, json=OK_BODY)

    req = ChatRequest("P", (ChatMessage("user", "hi"),), 100, timeout_s=90)
    await _provider(handler).complete(req, OAI)
    assert seen["timeout"]["read"] == 90


async def test_openai_compat_retries_429_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, text="slow down", headers={"retry-after": "0"})
        return httpx.Response(200, json=OK_BODY)

    monkeypatch.setattr("asyncio.sleep", _no_sleep)
    resp = await _provider(handler).complete(REQ, OAI)
    assert resp.text == "Hey!" and len(calls) == 2


async def test_openai_compat_does_not_retry_400() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(400, text="bad model")

    with pytest.raises(LLMBadRequest):
        await _provider(handler).complete(REQ, OAI)
    assert len(calls) == 1


async def test_retries_are_bounded() -> None:
    attempts = []

    async def always_timeout() -> None:
        attempts.append(1)
        raise LLMTimeout("t")

    with pytest.raises(LLMTimeout):
        await with_retries(always_timeout, attempts=3, sleep=_no_sleep)
    assert len(attempts) == 3


async def test_retry_after_is_honoured() -> None:
    delays: list[float] = []

    async def record(d: float) -> None:
        delays.append(d)

    async def flaky() -> str:
        if not delays:
            raise LLMRateLimited("429", retry_after_s=7)
        return "ok"

    assert await with_retries(flaky, sleep=record) == "ok"
    assert delays == [7]


# --- Anthropic (pure mapping) ---------------------------------------------
def test_anthropic_params_cache_and_thinking() -> None:
    p = anth.build_params(REQ, CLAUDE)
    assert p["system"][0] == {
        "type": "text",
        "text": "PERSONA",
        "cache_control": {"type": "ephemeral"},
    }
    assert p["system"][1] == {"type": "text", "text": "today"}  # volatile AFTER the breakpoint
    assert p["cache_control"] == {"type": "ephemeral"}
    assert p["thinking"] == {"type": "between_tools"}
    assert p["extra_body"] == {"custom": 1}
    assert p["messages"][-1]["role"] == "user"  # no prefill
    assert "temperature" not in p


@pytest.mark.parametrize(
    ("raw", "expected"), [("end_turn", "end"), ("max_tokens", "max_tokens"), ("refusal", "refusal")]
)
def test_anthropic_parse_message(raw: str, expected: str) -> None:
    msg = SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", text=""),
            SimpleNamespace(type="text", text="Hi!"),
        ],
        stop_reason=raw,
        model="claude-sonnet-5-5",
        usage=SimpleNamespace(
            input_tokens=10,
            output_tokens=5,
            cache_read_input_tokens=900,
            cache_creation_input_tokens=None,
        ),
        _request_id="req_1",
    )
    r = anth.parse_message(msg, latency_ms=42)
    assert r.text == "Hi!" and r.stop_reason == expected
    assert (r.usage.cache_read_tokens, r.usage.cache_write_tokens) == (900, 0)
