"""Builds the python-telegram-bot Application and registers guards, handlers and lifecycle hooks."""

import asyncio
import contextlib
import dataclasses

import structlog
from telegram import BotCommand, Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    TypeHandler,
    filters,
)

from octavia.bootstrap import build_context, close_context
from octavia.bot import guards, handlers
from octavia.bot.send import TelegramSender
from octavia.config import Settings
from octavia.context import AppContext
from octavia.core.analysis_worker import AnalysisWorker
from octavia.core.proactive_worker import ProactiveWorker
from octavia.memory import db as dbmod

log = structlog.get_logger()


async def _warm_up(ctx: AppContext) -> None:
    assert ctx.voice is not None
    try:
        await ctx.voice.warm_up()
        log.info("voice.ready")
    except Exception:  # a failed warm-up is retried (and reported) on the first voice note
        log.exception("voice.warmup_failed")


def build_application(settings: Settings) -> Application:
    async def on_startup(app: Application) -> None:
        ctx = await build_context(settings)
        app.bot_data["ctx"] = ctx
        if settings.analyst_enabled:
            # Plain asyncio task, NOT app.create_task: PTB waits for its own tasks on stop,
            # and this one loops forever. We stop it ourselves in on_shutdown.
            worker = AnalysisWorker(ctx)
            worker.start()
            app.bot_data["worker"] = worker
        if settings.nudge_enabled:  # Octavia texts first, at most once a day (V3)
            # Its own SQLite connection: one connection = one transaction, and the analyst
            # already uses ctx.bg_db (see ADR-017).
            own = dataclasses.replace(ctx, bg_db=await dbmod.connect(settings.database_path))
            proactive = ProactiveWorker(own, TelegramSender(app.bot, settings.allowed_user_id))
            proactive.start()
            app.bot_data["proactive"] = proactive
        if ctx.voice is not None:
            # Load Whisper + Kokoro in the background (~1 s): the first voice note is then fast.
            app.bot_data["voice_warmup"] = asyncio.create_task(_warm_up(ctx))
        with contextlib.suppress(Exception):  # the "/" menu in Telegram: nice to have
            await app.bot.set_my_commands(
                [
                    BotCommand("new", "Start a fresh conversation"),
                    BotCommand("stats", "Your progress"),
                    BotCommand("pronounce", "Pronunciation drill (read aloud)"),
                    BotCommand("nudge", "Daily check-in: on, off or a time"),
                    BotCommand("ping", "Bot status and budget"),
                ]
            )
        me = await app.bot.get_me()
        log.info("octavia.ready", bot=me.username)

    async def on_shutdown(app: Application) -> None:
        worker: AnalysisWorker | None = app.bot_data.get("worker")
        if worker:
            await worker.stop()
        proactive: ProactiveWorker | None = app.bot_data.get("proactive")
        if proactive:
            await proactive.stop()
            if proactive.ctx.bg_db is not None:
                await proactive.ctx.bg_db.close()
        ctx: AppContext | None = app.bot_data.get("ctx")
        if ctx:
            await close_context(ctx)
            log.info("context.closed")

    application = (
        Application.builder()
        .token(settings.telegram_bot_token.get_secret_value())
        # Sequential processing: one update at a time, in order. Simpler and safe for a
        # single-user bot (no race on the conversation history).
        .concurrent_updates(False)
        .post_init(on_startup)
        .post_shutdown(on_shutdown)
        .build()
    )

    # group -1 runs before the default group 0 → guards see every update first.
    application.add_handler(TypeHandler(Update, guards.guard), group=-1)

    application.add_handler(CommandHandler("start", handlers.start))
    application.add_handler(CommandHandler("ping", handlers.ping))
    application.add_handler(CommandHandler("new", handlers.new_session))
    application.add_handler(CommandHandler("stats", handlers.stats))
    application.add_handler(CommandHandler("pronounce", handlers.pronounce))
    application.add_handler(CommandHandler("nudge", handlers.nudge))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handlers.text_message))
    application.add_handler(MessageHandler(filters.VOICE, handlers.voice_message))
    application.add_error_handler(handlers.error_handler)

    return application
