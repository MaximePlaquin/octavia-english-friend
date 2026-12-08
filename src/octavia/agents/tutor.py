"""The tutor agent: turns (persona, history, new message) into one ChatRequest.

Prompt layout, from most stable to most volatile (for prompt caching):
    system_stable   = persona (identical for every session: cached across sessions)
    system_volatile = memory block, frozen per session (V1c, ADR-018): cached within a session
    messages        = trimmed history … + the new user message
No timestamps or ids in the persona: one changed byte would invalidate the cache.
"""

from octavia.core.history import trim_history
from octavia.llm.types import ChatMessage, ChatRequest
from octavia.prompts.loader import Prompt, load_prompt

TIP_MARK = "💡"


def split_tip(text: str) -> tuple[str, str | None]:
    """(body, tip line): the tip is everything from the first 💡 on."""
    i = text.find(TIP_MARK)
    if i < 0:
        return text.strip(), None
    return text[:i].strip(), text[i:].strip()


def tutor_prompt() -> Prompt:
    return load_prompt("tutor_system")


OPENER_NOTE = "(You texted me first, a while ago.)"


def build_tutor_request(
    history: list[tuple[str, str]],
    user_text: str,
    *,
    max_tokens: int,
    history_budget_tokens: int,
    prompt: Prompt | None = None,
    memory: str | None = None,
) -> ChatRequest:
    prompt = prompt or tutor_prompt()
    messages = [ChatMessage(role, content) for role, content in history]  # type: ignore[arg-type]
    if messages and messages[0].role == "assistant":
        # Octavia texted first (V3). A conversation must start with a user turn: add a short
        # stage note so her opener stays in context (and in the cached prefix).
        messages.insert(0, ChatMessage("user", OPENER_NOTE))
    messages.append(ChatMessage("user", user_text))
    return ChatRequest(
        system_stable=prompt.text,
        messages=tuple(trim_history(messages, history_budget_tokens)),
        max_tokens=max_tokens,
        system_volatile=memory or None,
    )
