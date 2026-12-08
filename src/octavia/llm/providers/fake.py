"""A fake provider: scripted replies, records every request. For tests and offline dev."""

from collections.abc import Callable, Sequence

from octavia.llm.types import ChatRequest, ChatResponse, ModelSpec, StopReason, Usage


class FakeProvider:
    name = "fake"

    def __init__(
        self,
        reply: str | Callable[[ChatRequest], str] = "Hey! That's so cool, tell me more?",
        stop_reason: StopReason = "end",
        error: Exception | None = None,
        replies: Sequence[str] | None = None,
    ) -> None:
        self._reply = reply
        # Optional script: consumed in order, the last one repeats (e.g. invalid then valid JSON).
        self.replies = list(replies) if replies else None
        self._stop_reason = stop_reason
        self.error = error
        self.requests: list[tuple[ChatRequest, ModelSpec]] = []

    async def complete(self, req: ChatRequest, spec: ModelSpec) -> ChatResponse:
        self.requests.append((req, spec))
        if self.error:
            raise self.error
        if self.replies:
            text = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        else:
            text = self._reply(req) if callable(self._reply) else self._reply
        chars = len(req.system_stable) + sum(len(m.content) for m in req.messages)
        return ChatResponse(
            text=text,
            stop_reason=self._stop_reason,
            raw_stop_reason=self._stop_reason,
            usage=Usage(input_tokens=chars // 4, output_tokens=max(1, len(text) // 4)),
            provider=self.name,
            model_id=spec.model_id,
            latency_ms=1,
        )

    async def aclose(self) -> None:
        return None
