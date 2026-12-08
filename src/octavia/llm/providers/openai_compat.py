"""Adapter for OpenAI-compatible `/chat/completions` APIs (OpenAI, Mistral, Gemini, Groq…).

Hand-written on purpose (~100 lines) so every step is visible: build JSON → POST → map errors
→ parse the reply → normalise usage. Retries are ours (see llm/retry.py).
"""

import time
from typing import Any

import httpx

from octavia.llm.errors import (
    LLMAuthError,
    LLMBadRequest,
    LLMError,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
)
from octavia.llm.retry import with_retries
from octavia.llm.types import ChatRequest, ChatResponse, ModelSpec, StopReason, Usage

_FINISH_REASONS: dict[str, StopReason] = {
    "stop": "end",
    "length": "max_tokens",
    "content_filter": "refusal",
}

# Reserved key in ModelSpec.params: some models want "max_completion_tokens" instead.
MAX_TOKENS_FIELD = "max_tokens_field"


def build_body(req: ChatRequest, spec: ModelSpec) -> dict[str, Any]:
    params = dict(spec.params)
    max_tokens_field = params.pop(MAX_TOKENS_FIELD, "max_tokens")
    system = req.system_stable + (f"\n\n{req.system_volatile}" if req.system_volatile else "")
    # Caching on these APIs is automatic and prefix-based: stable system prompt first.
    messages = [{"role": "system", "content": system}]
    messages += [{"role": m.role, "content": m.content} for m in req.messages]
    return {
        "model": spec.model_id,
        "messages": messages,
        max_tokens_field: req.max_tokens,
        **params,
    }


def parse_body(
    data: dict[str, Any], provider: str, spec: ModelSpec, latency_ms: int, request_id: str | None
) -> ChatResponse:
    choice = data["choices"][0]
    raw = choice.get("finish_reason")
    usage = data.get("usage") or {}
    prompt = int(usage.get("prompt_tokens") or 0)
    cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
    return ChatResponse(
        text=(choice.get("message") or {}).get("content") or "",
        stop_reason=_FINISH_REASONS.get(raw or "", "other"),
        raw_stop_reason=raw,
        # prompt_tokens INCLUDES cached tokens here: subtract to get uncached input.
        usage=Usage(
            input_tokens=max(0, prompt - cached),
            output_tokens=int(usage.get("completion_tokens") or 0),
            cache_read_tokens=cached,
        ),
        provider=provider,
        model_id=data.get("model") or spec.model_id,
        latency_ms=latency_ms,
        request_id=request_id,
    )


def error_from_status(status: int, body: str, retry_after: str | None) -> LLMError:
    msg = f"HTTP {status}: {body[:300]}"
    if status in (401, 403):
        return LLMAuthError(msg)
    if status == 429:
        try:
            return LLMRateLimited(msg, float(retry_after) if retry_after else None)
        except ValueError:
            return LLMRateLimited(msg)
    if status == 408 or status >= 500:
        return LLMUnavailable(msg)
    return LLMBadRequest(msg)


class OpenAICompatProvider:
    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str,
        timeout_s: float = 30,
        max_retries: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.name = name
        self._max_retries = max_retries
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + "/",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=httpx.Timeout(timeout_s, connect=5),
            transport=transport,
        )

    async def _once(
        self, body: dict[str, Any], spec: ModelSpec, timeout_s: float | None = None
    ) -> ChatResponse:
        start = time.perf_counter()
        timeout = httpx.Timeout(timeout_s, connect=5) if timeout_s else httpx.USE_CLIENT_DEFAULT
        try:
            resp = await self._client.post("chat/completions", json=body, timeout=timeout)
        except httpx.TimeoutException as exc:
            raise LLMTimeout(str(exc)) from exc
        except httpx.TransportError as exc:
            raise LLMUnavailable(str(exc)) from exc
        latency_ms = int((time.perf_counter() - start) * 1000)
        if resp.status_code >= 400:
            raise error_from_status(resp.status_code, resp.text, resp.headers.get("retry-after"))
        return parse_body(
            resp.json(), self.name, spec, latency_ms, resp.headers.get("x-request-id")
        )

    async def complete(self, req: ChatRequest, spec: ModelSpec) -> ChatResponse:
        body = build_body(req, spec)
        return await with_retries(
            lambda: self._once(body, spec, req.timeout_s), attempts=self._max_retries + 1
        )

    async def aclose(self) -> None:
        await self._client.aclose()
