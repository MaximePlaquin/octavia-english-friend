"""The tutor agent: turns (persona, history, new message) into one ChatRequest.

Prompt layout, from most stable to most volatile (for prompt caching):
    system_stable   = persona (later V1c: + memory summary, refreshed once per session)
    messages        = trimmed history … + the new user message
No timestamps or ids in the system prompt: one changed byte would invalidate the cache.
"""

from octavia.core.history import trim_history
from octavia.llm.types import ChatMessage, ChatRequest
from octavia.prompts.loader import Prompt, load_prompt


def tutor_prompt() -> Prompt:
    return load_prompt("tutor_system")


def build_tutor_request(
    history: list[tuple[str, str]],
    user_text: str,
    *,
    max_tokens: int,
    history_budget_tokens: int,
    prompt: Prompt | None = None,
) -> ChatRequest:
    prompt = prompt or tutor_prompt()
    messages = [ChatMessage(role, content) for role, content in history]  # type: ignore[arg-type]
    messages.append(ChatMessage("user", user_text))
    return ChatRequest(
        system_stable=prompt.text,
        messages=tuple(trim_history(messages, history_budget_tokens)),
        max_tokens=max_tokens,
    )
