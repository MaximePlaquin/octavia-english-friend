"""Sending helpers: Telegram limits and the "typing…" / "recording voice…" indicators."""

import asyncio
import contextlib
import re
from collections.abc import AsyncIterator

from telegram import Bot
from telegram.constants import ChatAction
from telegram.error import Forbidden, TelegramError

from octavia.core.proactive_worker import SendBlocked, SendFailed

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


class TelegramSender:
    """The `Sender` port of core/proactive_worker.py, for Telegram (private chat id = user id)."""

    def __init__(self, bot: Bot, chat_id: int) -> None:
        self.bot, self.chat_id = bot, chat_id

    async def send_text(self, text: str) -> int | None:
        message_id = None
        try:
            for chunk in split_for_telegram(text):
                sent = await self.bot.send_message(self.chat_id, chunk)
                message_id = message_id or sent.message_id
        except Forbidden as exc:  # the user blocked the bot
            raise SendBlocked(str(exc)) from exc
        except TelegramError as exc:  # timeout, network, API error
            raise SendFailed(type(exc).__name__) from exc
        return message_id
