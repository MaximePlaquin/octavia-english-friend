"""The port: what every LLM adapter must implement (ports & adapters / hexagonal architecture)."""

from typing import Protocol

from octavia.llm.types import ChatRequest, ChatResponse, ModelSpec


class LLMProvider(Protocol):
    name: str

    async def complete(self, req: ChatRequest, spec: ModelSpec) -> ChatResponse:
        """One completion. Raises octavia.llm.errors.LLMError subclasses on failure."""
        ...

    async def aclose(self) -> None: ...
