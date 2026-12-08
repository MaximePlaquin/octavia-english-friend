"""Telegram handlers (V0: static replies + echo, no LLM yet)."""

from datetime import UTC, datetime, timedelta

import structlog
from telegram import Update
from telegram.ext import ContextTypes

from octavia import __version__
from octavia.context import AppContext
from octavia.memory import repo_messages
from octavia.memory.migrate import get_schema_version

log = structlog.get_logger()

START_REPLY = (
    "Hey you! 👋 I'm Octavia. Native New Yorker, ex-Parisian, software engineer, "
    "and your new English buddy.\n\n"
    "I'm still getting set up, so for now I'll just echo what you say. "
    "Talk soon! ✨\n\n"
    "(Et oui, je parle français aussi si jamais tu bloques 😉)"
)

VOICE_NOT_YET_REPLY = (
    "Ooh, a voice note! 🎧 I can't listen to those just yet, "
    "but I'm working on it. Text me for now?"
)

FALLBACK_REPLY = "Oops, something went wrong on my side 😬 Try again in a minute?"


def format_uptime(delta: timedelta) -> str:
    total = int(delta.total_seconds())
    days, rest = divmod(total, 86_400)
    hours, rest = divmod(rest, 3_600)
    minutes, seconds = divmod(rest, 60)
    if days:
        return f"{days}d {hours}h {minutes}m"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m {seconds}s"


def _ctx(context: ContextTypes.DEFAULT_TYPE) -> AppContext:
    return context.bot_data["ctx"]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.effective_message
    await update.effective_message.reply_text(START_REPLY)


async def ping(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.effective_message
    app_ctx = _ctx(context)
    schema = await get_schema_version(app_ctx.db)
    n_messages = await repo_messages.count_messages(app_ctx.db)
    uptime = format_uptime(datetime.now(UTC) - app_ctx.started_at)
    await update.effective_message.reply_text(
        f"pong 🏓\nversion: {__version__}\nschema: v{schema}\n"
        f"messages stored: {n_messages}\nuptime: {uptime}"
    )


async def text_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    assert message and message.text
    app_ctx = _ctx(context)

    await repo_messages.add_message(
        app_ctx.db, "user", message.text, telegram_message_id=message.message_id
    )
    log.info("message.received", chars=len(message.text))
    log.debug("message.content", text=message.text)  # content only at DEBUG (privacy)

    reply = f"(echo) {message.text}"
    sent = await message.reply_text(reply)
    await repo_messages.add_message(
        app_ctx.db, "assistant", reply, telegram_message_id=sent.message_id
    )


async def voice_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.effective_message
    await update.effective_message.reply_text(VOICE_NOT_YET_REPLY)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Last line of defence: log the exception, tell the user something short."""
    log.error("bot.unhandled_error", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(FALLBACK_REPLY)
        except Exception:  # never let the error handler itself crash
            log.exception("bot.fallback_reply_failed")
