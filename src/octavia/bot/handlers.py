"""Telegram handlers: thin glue between Telegram and the orchestrator (no business logic)."""

from datetime import UTC, datetime, timedelta

import structlog
from telegram import Update
from telegram.ext import ContextTypes

from octavia import __version__
from octavia.bot.send import split_for_telegram, typing
from octavia.context import AppContext
from octavia.core.memory_view import load_snapshot, render_stats
from octavia.core.orchestrator import handle_user_text
from octavia.core.sessions import close_open_session
from octavia.llm.pricing import micros_to_eur
from octavia.memory import repo_messages
from octavia.memory.migrate import get_schema_version

log = structlog.get_logger()

START_REPLY = (
    "Hey you! 👋 I'm Octavia. New Yorker, ex-Parisian, software engineer, "
    "and your new English buddy.\n\n"
    "Just text me like you'd text a friend: your day, tech, a show you watched, anything. "
    "I'll keep the conversation going and help you sound more natural along the way ✨\n\n"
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
    day, month = await app_ctx.gateway.spent()
    s = app_ctx.settings
    await update.effective_message.reply_text(
        f"pong 🏓\nversion: {__version__}\nschema: v{schema}\n"
        f"messages stored: {n_messages}\nuptime: {uptime}\n"
        f"spent today: {micros_to_eur(day):.4f} € / {s.budget_daily_eur} €\n"
        f"spent this month: {micros_to_eur(month):.4f} € / {s.budget_monthly_eur} €"
    )


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.effective_message
    app_ctx = _ctx(context)
    snap = await load_snapshot(app_ctx.db, app_ctx.clock.now(), app_ctx.settings)
    day, month = await app_ctx.gateway.spent()
    await update.effective_message.reply_text(render_stats(snap, day, month, app_ctx.settings))


async def new_session(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.effective_message
    app_ctx = _ctx(context)
    await close_open_session(app_ctx.db, "telegram", app_ctx.clock.now())
    await update.effective_message.reply_text("Fresh start! ✨ What's up?")
    # The session just closed: analyse it now in the background (the reply is already sent).
    if worker := context.bot_data.get("worker"):
        worker.kick()


async def text_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    assert message and message.text
    app_ctx = _ctx(context)
    log.info("message.received", chars=len(message.text))
    log.debug("message.content", text=message.text)  # content only at DEBUG (privacy)

    async with typing(context.bot, message.chat_id):
        reply = await handle_user_text(
            app_ctx, message.text, "telegram", telegram_message_id=message.message_id
        )
    for chunk in split_for_telegram(reply.text):
        await message.reply_text(chunk)
    log.info("message.replied", status=reply.status, model=reply.model, cost_eur=reply.cost_eur)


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
