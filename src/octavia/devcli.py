"""Chat with Octavia in the terminal, without Telegram: `uv run octavia-chat`.

Same database, same budget, same orchestrator as the bot (sessions are kept apart by channel).
Commands: /debug (last call details) · /cost (spend) · /new (new session, analysed right away)
/analyze [id] (re-run the analyst) · /memory (what Octavia remembers) · /forget <id> · /quit
"""

import asyncio
import contextlib
import sys

from pydantic import ValidationError

from octavia.bootstrap import build_context, close_context
from octavia.config import Settings
from octavia.context import AppContext
from octavia.core.analysis import AnalysisOutcome, analyze_session, forget_session
from octavia.core.analysis_worker import sweep_once
from octavia.core.drill import DrillTurn, handle_drill_voice, start_drill, stop_drill
from octavia.core.memory_view import load_snapshot, render_report, render_stats, render_summary
from octavia.core.orchestrator import handle_user_text
from octavia.core.proactive import Job
from octavia.core.proactive_worker import compose, decide, nudge_command
from octavia.llm.pricing import micros_to_eur
from octavia.logging_setup import setup_logging
from octavia.memory import repo_llm_calls, repo_pronunciation, repo_sessions

HELP = (
    "Commands: /debug · /cost · /new · /stats · /analyze [id] · /memory · /forget <id> · "
    "/pronounce [sound|stop|skip] · /attempt <audio file> · "
    "/nudge [on|off|HH:MM|due|preview|weekly] · /quit"
)


def _print_drill(turn: DrillTurn) -> None:
    for out in turn.outputs:
        if out.text:
            print(f"\noctavia › {out.text}")
        if out.speech is not None:
            print(f"   (🔊 voice note, {out.speech.duration_s:.1f} s)")
    if turn.voice is not None and turn.voice.reply is not None:
        print(f"\noctavia › {turn.voice.reply.text}")
    print()


async def _attempt(ctx: AppContext, arg: str) -> None:
    """Replay a recording (m4a from Voice Memos, wav, ogg…) as a drill attempt."""
    from pathlib import Path

    path = Path(arg).expanduser()
    if not path.is_file():
        print("Usage: /attempt <path to an audio file>")
        return
    turn = await handle_drill_voice(ctx, path.read_bytes(), "cli")
    if turn.status == "no_drill":
        print("(no drill running: /pronounce first)")
        return
    _print_drill(turn)
    row = await repo_pronunciation.last_attempt(ctx.db)
    if row and row["expected_phones"]:
        print(f"   expected: {row['expected_phones']}\n   heard:    {row['heard_phones']}\n")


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


def _describe(o: AnalysisOutcome) -> str:
    if o.status == "ok":
        dropped = f" · {sum(o.dropped.values())} dropped" if o.dropped else ""
        return (
            f"(session {o.session_id} analysed: {o.errors} errors · {o.expressions} expressions "
            f"· {o.facts} facts{dropped} · {o.calls} call(s) · {o.cost_eur_micros / 1e6:.4f} €)"
        )
    reason = f" ({o.reason})" if o.reason else ""
    return f"(session {o.session_id}: {o.status}{reason})"


async def _analyze(ctx: AppContext, arg: str) -> str:
    """/analyze: the open cli session (closed first), else the last one; or a given id."""
    if arg:
        if not arg.isdigit():
            return "Usage: /analyze [session id]"
        sid = int(arg)
    else:
        last = await repo_sessions.last_for_channel(ctx.db, "cli")
        if last is None:
            return "(no cli session yet)"
        sid = int(last["id"])
    print(f"(analysing session {sid}…)")
    return _describe(await analyze_session(ctx, sid, force=True))


async def _main() -> None:
    try:
        settings = Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        print(f"❌ Invalid configuration: {exc}", file=sys.stderr)
        sys.exit(1)
    setup_logging("WARNING" if settings.log_level == "INFO" else settings.log_level, "console")
    ctx = await build_context(settings)
    print(f"💬 Octavia (terminal). {HELP}\n")
    if settings.analyst_enabled:
        # No background task here (input() blocks): catch up on finished sessions at start.
        for outcome in await sweep_once(ctx):
            print(_describe(outcome))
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
                current = await repo_sessions.find_open(ctx.db, "cli")
                if current is not None and settings.analyst_enabled:
                    print(f"(analysing session {current['id']}…)")
                    print(_describe(await analyze_session(ctx, int(current["id"]), force=True)))
                elif current is not None:
                    await repo_sessions.close_session(
                        ctx.db, current["id"], ctx.clock.now().isoformat(timespec="seconds")
                    )
                await stop_drill(ctx, "cli", "new_session")
                print("(new session)")
            elif text.startswith("/pronounce"):
                _print_drill(await start_drill(ctx, "cli", text.removeprefix("/pronounce")))
            elif text.startswith("/attempt"):
                await _attempt(ctx, text.removeprefix("/attempt").strip())
            elif text.startswith("/nudge"):
                arg = text.removeprefix("/nudge").strip()
                if arg == "due":
                    d = await decide(ctx)
                    print(f"(now: {d.reason}{' → ' + d.job.dedupe_key if d.job else ''})")
                elif arg in ("preview", "weekly"):
                    today = ctx.clock.now().astimezone(settings.tz).date()
                    kind = "weekly" if arg == "weekly" else "daily"
                    n = await compose(ctx, Job(kind, f"preview:{today}", today), [])
                    print(f"(brief: {n.brief.kind} {n.brief.target or ''} · {n.source})")
                    print(f"\noctavia › {n.text}\n")
                else:
                    print(await nudge_command(ctx, arg))
            elif text.startswith("/analyze"):
                print(await _analyze(ctx, text.removeprefix("/analyze").strip()))
            elif text == "/stats":
                day, month = await ctx.gateway.spent()
                snap = await load_snapshot(ctx.db, ctx.clock.now(), settings)
                print(render_stats(snap, day, month, settings))
            elif text == "/memory":
                snap = await load_snapshot(ctx.db, ctx.clock.now(), settings)
                print(render_report(snap))
                print("\n--- summary for Octavia's prompt (V1c) ---")
                print(
                    render_summary(snap, today=ctx.clock.now().astimezone(settings.tz).date())
                    or "(empty)"
                )
            elif text.startswith("/forget"):
                arg = text.removeprefix("/forget").strip()
                ok = arg.isdigit() and await forget_session(ctx, int(arg))
                print(f"(session {arg} forgotten)" if ok else "Usage: /forget <session id>")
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
