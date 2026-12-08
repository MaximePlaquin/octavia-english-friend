"""Proactive messages, the I/O side (V3, ADR-021): compose, claim, send, record.

core/ never imports telegram: sending goes through the `Sender` port, implemented in bot/send.py.

At-most-once (ADR-006): the day is CLAIMED in SQLite before composing and sending. A crash in
between leaves a 'pending' row that becomes 'abandoned': one lost nudge, never two.
"""

import asyncio
import contextlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal, Protocol

import structlog

from octavia.agents.tutor import tutor_prompt
from octavia.config import nudge_time_ok
from octavia.context import AppContext
from octavia.core.memory_view import load_snapshot, render_session_memory
from octavia.core.proactive import (
    Decision,
    Job,
    NudgeBrief,
    ProactiveConfig,
    SentRecord,
    due_job,
    parse_time,
    render_brief,
    render_weekly,
    select_brief,
    template_text,
    validate_nudge,
    week_stats,
)
from octavia.llm.errors import BudgetExceeded, LLMError
from octavia.llm.types import ChatMessage, ChatRequest
from octavia.memory import repo_memory, repo_proactive
from octavia.prompts.loader import load_prompt

log = structlog.get_logger()
STALE_PENDING = timedelta(minutes=10)
RECENT_DAYS = 14


class SendBlocked(Exception):
    """The user blocked the bot (Telegram 403)."""


class SendFailed(Exception):
    """Network or API error: the message may or may not have arrived. No retry."""


class Sender(Protocol):
    async def send_text(self, text: str) -> int | None: ...  # returns the message id


@dataclass(frozen=True)
class ComposedNudge:
    brief: NudgeBrief
    text: str
    source: Literal["llm", "template"]


def _db(ctx: AppContext):  # noqa: ANN202
    return ctx.bg_db or ctx.db


def _records(rows: Sequence) -> list[SentRecord]:  # noqa: ANN001
    return [
        SentRecord(
            local_date=date.fromisoformat(r["local_date"]),
            job=r["job"],
            status=r["status"],
            sent_at=datetime.fromisoformat(r["sent_at"]) if r["sent_at"] else None,
            content_kind=r["content_kind"],
            target=r["target"],
        )
        for r in rows
    ]


async def _state(ctx: AppContext) -> tuple[ProactiveConfig, list[SentRecord], datetime | None]:
    db, now = _db(ctx), ctx.clock.now()
    prefs = await repo_proactive.get_prefs(db)
    cfg = ProactiveConfig.build(ctx.settings, prefs)
    since = now.astimezone(cfg.tz).date() - timedelta(days=RECENT_DAYS)
    recent = _records(await repo_proactive.recent(db, since))
    return cfg, recent, await repo_proactive.last_practice_at(db)


async def decide(ctx: AppContext) -> Decision:
    cfg, recent, last = await _state(ctx)
    return due_job(ctx.clock.now(), last, recent, cfg)


async def compose(ctx: AppContext, job: Job, recent: Sequence[SentRecord]) -> ComposedNudge:
    db, s, now = _db(ctx), ctx.settings, ctx.clock.now()
    today = job.local_date
    snap = await load_snapshot(db, now, s)
    top = snap.weaknesses[0].category if snap.weaknesses else None
    if job.kind == "weekly":
        raw = await repo_proactive.week_activity(db, now - timedelta(days=7))
        stats = week_stats(raw, s.tz, top)
        if stats.sessions or stats.pron_tries:
            return ComposedNudge(NudgeBrief("weekly", None), render_weekly(stats), "template")
        # A silent week: a friendly daily nudge instead of a page of zeros.
    brief = select_brief(
        today,
        facts=[dict(f) for f in await repo_memory.facts(db)],
        weaknesses=[(w.category, w.example) for w in snap.weaknesses],
        expressions=[dict(e) for e in snap.expressions],
        sound_rates=snap.sound_rates,
        recent=recent,
        pronounce_available=ctx.pronunciation is not None,
        followup_max_age_days=s.followup_max_age_days,
    )
    if not s.nudge_llm_enabled:
        return ComposedNudge(brief, template_text(brief, today), "template")

    persona = tutor_prompt()
    request = ChatRequest(
        system_stable=persona.text,
        messages=(ChatMessage("user", render_brief(brief, today)),),
        max_tokens=s.nudge_max_tokens,
        system_volatile=render_session_memory(snap, today)
        + "\n\n"
        + load_prompt("nudge_system").text,
    )
    try:
        result = await ctx.gateway.complete(
            request,
            purpose="proactive",
            role="tutor",
            prompt_version=persona.version,
            deadline_s=30,
            defer_on_degrade=True,
        )
    except (BudgetExceeded, LLMError) as exc:
        log.info("proactive.template_fallback", reason=type(exc).__name__)
        return ComposedNudge(brief, template_text(brief, today), "template")
    text = None
    if result.response.stop_reason not in ("refusal", "max_tokens"):
        text = validate_nudge(result.response.text, s.nudge_max_words)
    if text is None:
        log.info("proactive.template_fallback", reason="invalid_output")
        log.debug("proactive.rejected_text", text=result.response.text)  # content: DEBUG only
        return ComposedNudge(brief, template_text(brief, today), "template")
    return ComposedNudge(brief, text, "llm")


async def run_proactive_once(ctx: AppContext, sender: Sender) -> str:
    """One tick. Returns what happened (for logs and tests)."""
    db, now = _db(ctx), ctx.clock.now()
    await repo_proactive.abandon_stale(db, now - STALE_PENDING)
    cfg, recent, last = await _state(ctx)
    decision = due_job(now, last, recent, cfg)
    if decision.job is None:
        return decision.reason
    job = decision.job
    send_id = await repo_proactive.claim(db, job.dedupe_key, job.kind, job.local_date, now)
    if send_id is None:
        return "claimed elsewhere"
    try:
        nudge = await compose(ctx, job, recent)
        await repo_proactive.set_content(
            db, send_id, nudge.brief.kind, nudge.brief.target, nudge.text, nudge.source
        )
        # The user may have started typing while we composed: then stay quiet today.
        latest = await repo_proactive.last_practice_at(db)
        if latest is not None and (last is None or latest > last):
            await repo_proactive.mark_failed(db, send_id, "user_active")
            return "user became active"
        try:
            tg_id = await sender.send_text(nudge.text)
        except SendBlocked:
            await repo_proactive.mark_failed(db, send_id, "blocked")
            await repo_proactive.set_pref(db, "nudge_enabled", "0", ctx.clock.now())
            await repo_proactive.set_pref(db, "nudge_paused_reason", "blocked", ctx.clock.now())
            log.warning("proactive.blocked")
            return "blocked"
        except SendFailed as exc:
            await repo_proactive.mark_failed(db, send_id, "network")
            log.warning("proactive.send_failed", error=str(exc))
            return "send failed"
        await repo_proactive.mark_sent(db, send_id, nudge.text, tg_id, ctx.clock.now())
    except Exception:
        log.exception("proactive.internal_error")
        await repo_proactive.mark_failed(db, send_id, "internal")
        return "internal error"
    log.info("proactive.sent", job=job.kind, kind=nudge.brief.kind, source=nudge.source)
    return f"sent {job.kind}/{nudge.brief.kind} ({nudge.source})"


async def nudge_command(ctx: AppContext, arg: str) -> str:
    """/nudge [on | off | HH:MM]: shared by Telegram and the terminal."""
    db, now = _db(ctx), ctx.clock.now()
    arg = arg.strip().lower()
    if arg == "off":
        await repo_proactive.set_pref(db, "nudge_enabled", "0", now)
        return "Okay, I won't text you first 🤐 /nudge on whenever you miss me."
    if arg == "on":
        await repo_proactive.set_pref(db, "nudge_enabled", "1", now)
        await repo_proactive.set_pref(db, "nudge_paused_reason", None, now)
        arg = ""
    elif arg:
        t = parse_time(arg)
        if t is None or not nudge_time_ok(t, ctx.settings.nudge_window_minutes):
            latest = ctx.settings.nudge_window_minutes // 60
            return f"Pick a time like 19:00, between 07:00 and {23 - latest}:00 🙂"
        await repo_proactive.set_pref(db, "nudge_time", t.strftime("%H:%M"), now)
        return f"Deal! I'll check on you around {t.strftime('%H:%M')} ⏰"
    prefs = await repo_proactive.get_prefs(db)
    cfg = ProactiveConfig.build(ctx.settings, prefs)
    if not cfg.enabled:
        why = " (you blocked me for a bit)" if prefs.get("nudge_paused_reason") == "blocked" else ""
        return f"Daily check-in: off{why}. /nudge on to turn it back on."
    return (
        f"Daily check-in: on, around {cfg.nudge_time.strftime('%H:%M')} ⏰ "
        "(only on days we haven't talked yet).\n/nudge off · /nudge 18:30"
    )


class ProactiveWorker:
    """Every PROACTIVE_TICK_SECONDS: is a message due, and not sent yet? (ADR-015 pattern)"""

    def __init__(self, ctx: AppContext, sender: Sender, *, interval_s: float | None = None):
        self.ctx, self.sender = ctx, sender
        self.interval_s = interval_s or ctx.settings.proactive_tick_seconds
        self._stop = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="proactive-worker")
        log.info("proactive.worker_started", interval_s=self.interval_s)

    async def stop(self, timeout_s: float = 5) -> None:
        if self._task is None:
            return
        self._stop.set()
        try:
            await asyncio.wait_for(asyncio.shield(self._task), timeout_s)
        except TimeoutError:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _run(self) -> None:
        while not self._stop.is_set():
            try:
                outcome = await run_proactive_once(self.ctx, self.sender)
                log.debug("proactive.tick", outcome=outcome)
            except Exception:  # the loop must never die
                log.exception("proactive.tick_failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), self.interval_s)
