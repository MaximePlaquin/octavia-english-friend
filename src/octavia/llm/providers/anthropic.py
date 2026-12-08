"""Adapter for Claude, through the official `anthropic` SDK (AsyncAnthropic).

Why the SDK here: prompt caching (`cache_control`), typed errors, and built-in retries with
backoff that honour `retry-after`. We do NOT add our own retry loop on top (ADR-010):
the SDK's `max_retries` is the single source of retries for this provider.

Pure functions `build_params` / `parse_message` hold the logic so they can be unit-tested.
"""

import time
from typing import Any

import anthropic
import structlog

from octavia.llm.errors import (
    LLMAuthError,
    LLMBadRequest,
    LLMError,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
)
from octavia.llm.types import ChatRequest, ChatResponse, ModelSpec, StopReason, Usage

_STOP_REASONS: dict[str, StopReason] = {
    "end_turn": "end",
    "stop_sequence": "end",
    "max_tokens": "max_tokens",
    "refusal": "refusal",
}
# Request fields the SDK knows as keyword arguments; anything else goes in extra_body.
_SDK_KWARGS = {"thinking", "output_config", "stop_sequences", "metadata", "speed"}
EPHEMERAL = {"type": "ephemeral"}


def build_params(req: ChatRequest, spec: ModelSpec) -> dict[str, Any]:
    # 1st cache breakpoint: end of the stable system prompt (persona). Volatile text comes after.
    system: list[dict[str, Any]] = [
        {"type": "text", "text": req.system_stable, "cache_control": EPHEMERAL}
    ]
    if req.system_volatile:
        system.append({"type": "text", "text": req.system_volatile})

    params: dict[str, Any] = {
        "model": spec.model_id,
        "max_tokens": req.max_tokens,
        "system": system,
        "messages": [{"role": m.role, "content": m.content} for m in req.messages],
        # 2nd breakpoint (automatic): caches the conversation up to the last message,
        # so the next turn re-reads the history from cache.
        "cache_control": EPHEMERAL,
    }
    extra = {k: v for k, v in spec.params.items() if k not in _SDK_KWARGS}
    params.update({k: v for k, v in spec.params.items() if k in _SDK_KWARGS})
    if extra:
        params["extra_body"] = extra
    return params


def parse_message(msg: Any, latency_ms: int) -> ChatResponse:
    text = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text")
    u = msg.usage
    return ChatResponse(
        text=text,
        stop_reason=_STOP_REASONS.get(msg.stop_reason or "", "other"),
        raw_stop_reason=msg.stop_reason,
        usage=Usage(
            input_tokens=u.input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            cache_read_tokens=getattr(u, "cache_read_input_tokens", None) or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", None) or 0,
        ),
        provider="anthropic",
        model_id=msg.model,
        latency_ms=latency_ms,
        request_id=getattr(msg, "_request_id", None),
    )


def map_error(exc: anthropic.AnthropicError) -> LLMError:
    # Order matters: APITimeoutError is a subclass of APIConnectionError.
    if isinstance(exc, anthropic.APITimeoutError):
        return LLMTimeout(str(exc))
    if isinstance(exc, anthropic.APIConnectionError):
        return LLMUnavailable(str(exc))
    if isinstance(exc, anthropic.RateLimitError):
        return LLMRateLimited(str(exc))
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return LLMAuthError(str(exc))
    if isinstance(exc, anthropic.APIStatusError) and exc.status_code >= 500:
        return LLMUnavailable(str(exc))
    if isinstance(exc, anthropic.APIStatusError):
        return LLMBadRequest(str(exc))
    return LLMError(str(exc))


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, timeout_s: float = 30, max_retries: int = 2) -> None:
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key,
            timeout=anthropic.Timeout(timeout_s, connect=5.0),
            max_retries=max_retries,
        )

    async def complete(self, req: ChatRequest, spec: ModelSpec) -> ChatResponse:
        start = time.perf_counter()
        try:
            client = (
                self._client.with_options(timeout=anthropic.Timeout(req.timeout_s, connect=5.0))
                if req.timeout_s
                else self._client
            )
            msg = await client.messages.create(**build_params(req, spec))
        except anthropic.AnthropicError as exc:
            raise map_error(exc) from exc
        resp = parse_message(msg, int((time.perf_counter() - start) * 1000))
        if resp.stop_reason == "refusal":
            details = getattr(msg, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            structlog.get_logger().warning("llm.refusal", category=category)
        return resp

    async def aclose(self) -> None:
        await self._client.close()
