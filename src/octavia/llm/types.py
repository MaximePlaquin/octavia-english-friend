"""Provider-neutral types: the only LLM vocabulary the rest of the app knows.

Each adapter (Anthropic, OpenAI-compatible, fake) translates to/from these.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["user", "assistant"]
# Normalised reasons why a model stopped writing:
#   end        – it finished its answer (the only "normal" case)
#   max_tokens – it was cut off by our max_tokens limit
#   refusal    – it declined to answer (safety classifier / content filter)
#   other      – anything else (logged with the raw provider value)
StopReason = Literal["end", "max_tokens", "refusal", "other"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str


@dataclass(frozen=True)
class ChatRequest:
    # Cacheable prefix: persona (+ memory summary in V1c). Must NOT contain timestamps/ids.
    system_stable: str
    # Trimmed history + current user turn. Must end with a "user" message (no prefill).
    messages: tuple[ChatMessage, ...]
    max_tokens: int
    # Per-request bits, placed AFTER the cache breakpoint.
    system_volatile: str | None = None
    # Per-attempt provider timeout override (e.g. the analyst writes long JSON). None = default.
    timeout_s: float | None = None

    def __post_init__(self) -> None:
        if not self.messages or self.messages[-1].role != "user":
            raise ValueError("ChatRequest.messages must end with a user message")


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0  # UNCACHED input (normalised across providers)
    output_tokens: int = 0  # includes thinking tokens, if any
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass(frozen=True)
class ChatResponse:
    text: str
    stop_reason: StopReason
    raw_stop_reason: str | None
    usage: Usage
    provider: str
    model_id: str
    latency_ms: int
    request_id: str | None = None


@dataclass(frozen=True)
class ModelSpec:
    """One entry of config/models.toml: a model plus its prices and request params."""

    alias: str
    provider: str
    model_id: str
    input_usd_per_mtok: float
    output_usd_per_mtok: float
    cache_read_usd_per_mtok: float = 0.0
    cache_write_usd_per_mtok: float = 0.0
    params: Mapping[str, Any] = field(default_factory=dict)
    prices_checked_on: str = ""
