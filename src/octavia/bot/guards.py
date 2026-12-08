"""Entry guardrails, run BEFORE any handler (handler group -1).

Order matters:
1. AUTH        – only the allowed user, only in a private chat. Strangers get silence.
2. IDEMPOTENCY – an update already seen is dropped (at-most-once delivery).
3. INPUT CAP   – oversized text, and overlong/oversized voice notes, are refused.

Raising `ApplicationHandlerStop` stops the update here: no other handler sees it.
The decision logic is in small pure functions so it can be unit-tested without Telegram.
"""

import structlog
from telegram import Update
from telegram.constants import ChatType
from telegram.ext import ApplicationHandlerStop, ContextTypes

from octavia.context import AppContext
from octavia.memory import repo_updates

log = structlog.get_logger()

TOO_LONG_REPLY = (
    "Whoa, that's a lot of text! 😅 Could you send it in smaller pieces "
    "(under {limit} characters)? It's easier for me to give you good feedback."
)


def is_authorized(user_id: int | None, chat_type: str | None, allowed_user_id: int) -> bool:
    return user_id == allowed_user_id and chat_type == ChatType.PRIVATE


VOICE_TOO_LONG_REPLY = (
    "That's a long voice note! 😅 Could you keep them under {minutes} minutes? "
    "Shorter ones are easier for me to answer well."
)


def is_too_long(text: str | None, max_chars: int) -> bool:
    return text is not None and len(text) > max_chars


def is_voice_too_long(
    duration_s: int | None, size_bytes: int | None, max_seconds: int, max_bytes: int
) -> bool:
    return (duration_s or 0) > max_seconds or (size_bytes or 0) > max_bytes


async def guard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    app_ctx: AppContext = context.bot_data["ctx"]
    settings = app_ctx.settings

    # Every log line emitted while handling this update carries its update_id.
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(update_id=update.update_id)

    user = update.effective_user
    chat = update.effective_chat

    # 1. AUTH
    if not is_authorized(
        user.id if user else None, chat.type if chat else None, settings.allowed_user_id
    ):
        log.warning(
            "guard.unauthorized",
            user_id=user.id if user else None,
            chat_type=chat.type if chat else None,
        )
        raise ApplicationHandlerStop

    # 2. IDEMPOTENCY
    if not await repo_updates.mark_processed(app_ctx.db, update.update_id):
        log.info("guard.duplicate_update")
        raise ApplicationHandlerStop

    # 3. INPUT CAP
    message = update.effective_message
    if message and is_too_long(message.text, settings.max_input_chars):
        log.info("guard.input_too_long", chars=len(message.text or ""))
        await message.reply_text(TOO_LONG_REPLY.format(limit=settings.max_input_chars))
        raise ApplicationHandlerStop
    if (
        message
        and message.voice
        and is_voice_too_long(
            message.voice.duration,
            message.voice.file_size,
            settings.max_voice_seconds,
            settings.max_voice_bytes,
        )
    ):
        log.info("guard.voice_too_long", seconds=message.voice.duration)
        minutes = max(1, settings.max_voice_seconds // 60)
        await message.reply_text(VOICE_TOO_LONG_REPLY.format(minutes=minutes))
        raise ApplicationHandlerStop
