"""Chat with Octavia in the terminal, without Telegram: `uv run octavia-chat`.

Same database, same budget, same orchestrator as the bot (sessions are kept apart by channel).
Commands: /debug (last call details) · /cost (spend) · /new (new session) · /quit
"""

import asyncio
import contextlib
import sys

from pydantic import ValidationError

from octavia.bootstrap import build_context, close_context
from octavia.config import Settings
from octavia.context import AppContext
from octavia.core.orchestrator import handle_user_text
from octavia.core.sessions import close_open_session
from octavia.llm.pricing import micros_to_eur
from octavia.logging_setup import setup_logging
from octavia.memory import repo_llm_calls

HELP = "Commands: /debug · /cost · /new · /quit"


async def _debug(ctx: AppContext) -> str:
    row = await repo_llm_calls.last_call(ctx.db)
    if row is None:
        return "(no LLM call yet)"
    return (
        f"model={row['model']} status={row['status']} stop={row['stop_reason']}\n"
        f"tokens: in={row['input_tokens']} cache_read={row['cache_read_tokens']} "
        f"cache_write={row['cache_write_tokens']} out={row['output_tokens']}\n"
        f"cost={micros_to_eur(row['cost_eur_micros']):.5f} € latency={row['latency_ms']} ms "
        f"prompt={row['prompt_version']}"
    )


async def _cost(ctx: AppContext) -> str:
    day, month = await ctx.gateway.spent()
    s = ctx.settings
    return (
        f"today: {micros_to_eur(day):.4f} € / {s.budget_daily_eur} € · "
        f"month: {micros_to_eur(month):.4f} € / {s.budget_monthly_eur} €"
    )


async def _main() -> None:
    try:
        settings = Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        print(f"❌ Invalid configuration: {exc}", file=sys.stderr)
        sys.exit(1)
    setup_logging("WARNING" if settings.log_level == "INFO" else settings.log_level, "console")
    ctx = await build_context(settings)
    print(f"💬 Octavia (terminal). {HELP}\n")
    try:
        while True:
            try:
                # Blocking input() on purpose: nothing else runs while we wait for the user.
                # (In a worker thread, Ctrl+C would cancel the task but leave the thread stuck
                # in input(), and the process would hang on exit.)
                text = input("you › ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not text:
                continue
            if text == "/quit":
                break
            if text == "/help":
                print(HELP)
            elif text == "/debug":
                print(await _debug(ctx))
            elif text == "/cost":
                print(await _cost(ctx))
            elif text == "/new":
                await close_open_session(ctx.db, "cli", ctx.clock.now())
                print("(new session)")
            else:
                reply = await handle_user_text(ctx, text, "cli")
                print(f"\noctavia › {reply.text}\n")
    finally:
        await close_context(ctx)


def run() -> None:
    # Ctrl+C during an LLM call: the context is already closed by `finally` in _main.
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_main())
    print("\nbye 👋")
