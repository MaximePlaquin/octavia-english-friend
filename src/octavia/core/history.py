"""Keeps the conversation history under a token budget, cutting in steps.

Why "steps" instead of "drop the oldest message each turn":
prompt caching works on the PREFIX of the request. If the start of the history moved by one
message every turn, the cache would never hit. So we drop the oldest messages in chunks of
CHUNK: the first kept message stays the same for many turns, until the next cut.
"""

from octavia.core.tokens import estimate_message
from octavia.llm.types import ChatMessage

CHUNK = 6  # messages dropped per step (~3 exchanges)


def trim_history(messages: list[ChatMessage], budget_tokens: int) -> list[ChatMessage]:
    """Return a suffix of `messages` that fits the budget and starts with a user turn.

    The last message (the current user turn) is always kept, even if it alone exceeds the budget.
    """
    if not messages:
        return []
    sizes = [estimate_message(m) for m in messages]
    drop = 0
    while drop < len(messages) - 1 and sum(sizes[drop:]) > budget_tokens:
        drop = min(drop + CHUNK, len(messages) - 1)
    kept = messages[drop:]
    # A conversation must start with a user message.
    while len(kept) > 1 and kept[0].role != "user":
        kept = kept[1:]
    return kept
