"""A fake provider: scripted replies, records every request. For tests and offline dev."""

from collections.abc import Callable

from octavia.llm.types import ChatRequest, ChatResponse, ModelSpec, StopReason, Usage


class FakeProvider:
    name = "fake"

    def __init__(
        self,
        reply: str | Callable[[ChatRequest], str] = "Hey! That's so cool, tell me more?",
        stop_reason: StopReason = "end",
        error: Exception | None = None,
    ) -> None:
        self._reply = reply
        self._stop_reason = stop_reason
        self.error = error
        self.requests: list[tuple[ChatRequest, ModelSpec]] = []

    async def complete(self, req: ChatRequest, spec: ModelSpec) -> ChatResponse:
        self.requests.append((req, spec))
        if self.error:
            raise self.error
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
