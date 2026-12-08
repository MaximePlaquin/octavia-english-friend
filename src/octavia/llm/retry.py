"""Bounded retries with exponential backoff + full jitter (used by the OpenAI-compatible adapter).

- Only *transient* errors are retried (timeouts, 429, 5xx, network): `LLMError.retryable`.
- Delay before attempt n+1: random(0, min(cap, base × 2^n))  ("full jitter": spreads retries out).
- A server-provided Retry-After wins (capped), because the server knows best.
- A strict maximum number of attempts: an LLM call may be billed even when it fails.
"""

import asyncio
import random
from collections.abc import Awaitable, Callable

import structlog

from octavia.llm.errors import LLMError, LLMRateLimited

log = structlog.get_logger()

MAX_RETRY_AFTER_S = 20.0


async def with_retries[T](
    fn: Callable[[], Awaitable[T]],
    *,
    attempts: int = 3,
    base_s: float = 1.0,
    cap_s: float = 8.0,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    rand: Callable[[], float] = random.random,
) -> T:
    for attempt in range(1, attempts + 1):
        try:
            return await fn()
        except LLMError as exc:
            if not exc.retryable or attempt == attempts:
                raise
            delay = rand() * min(cap_s, base_s * 2 ** (attempt - 1))
            if isinstance(exc, LLMRateLimited) and exc.retry_after_s is not None:
                delay = min(exc.retry_after_s, MAX_RETRY_AFTER_S)
            log.warning(
                "llm.retry", attempt=attempt, error=type(exc).__name__, delay_s=round(delay, 2)
            )
            await sleep(delay)
    raise AssertionError("unreachable")
