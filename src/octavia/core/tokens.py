"""Cheap, conservative token estimates (no tokenizer dependency).

Real tokenizers average ~4 characters per token in English. We divide by 3 on purpose:
over-estimating is safe (budget checks, history trimming), under-estimating is not.
The real counts come back in every response's usage and are what we bill.
"""

import math

from octavia.llm.types import ChatMessage, ChatRequest

CHARS_PER_TOKEN = 3.0
PER_MESSAGE_OVERHEAD = 4  # role markers etc.


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def estimate_message(msg: ChatMessage) -> int:
    return estimate_tokens(msg.content) + PER_MESSAGE_OVERHEAD


def estimate_request(req: ChatRequest) -> int:
    system = req.system_stable + (req.system_volatile or "")
    return estimate_tokens(system) + sum(estimate_message(m) for m in req.messages)
