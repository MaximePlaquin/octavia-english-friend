"""Sending helpers: Telegram limits and the "typing…" / "recording voice…" indicators."""

import asyncio
import contextlib
import re
from collections.abc import AsyncIterator

from telegram import Bot
from telegram.constants import ChatAction

TELEGRAM_MAX_CHARS = 4096


def split_for_telegram(text: str, limit: int = TELEGRAM_MAX_CHARS) -> list[str]:
    """Split into chunks ≤ limit, preferring paragraph, then sentence, then word boundaries."""
    chunks: list[str] = []
    rest = text
    while len(rest) > limit:
        window = rest[:limit]
        cut = window.rfind("\n\n")
        if cut <= 0:
            ends = [m.end() for m in re.finditer(r"[.!?…]\s", window)]
            cut = ends[-1] if ends else window.rfind(" ")
        if cut <= 0:
            cut = limit
        chunks.append(rest[:cut])
        rest = rest[cut:]
    chunks.append(rest)
    return [c for c in chunks if c]


@contextlib.asynccontextmanager
async def chat_action(
    bot: Bot, chat_id: int, action: str = ChatAction.TYPING
) -> AsyncIterator[None]:
    """Keep "typing…" (or "recording voice…") visible while we work (~5 s per call)."""

    async def loop() -> None:
        while True:
            with contextlib.suppress(Exception):
                await bot.send_chat_action(chat_id, action)
            await asyncio.sleep(4)

    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def typing(bot: Bot, chat_id: int) -> contextlib.AbstractAsyncContextManager[None]:
    return chat_action(bot, chat_id, ChatAction.TYPING)


def recording_voice(bot: Bot, chat_id: int) -> contextlib.AbstractAsyncContextManager[None]:
    return chat_action(bot, chat_id, ChatAction.RECORD_VOICE)
