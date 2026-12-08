"""analyze_session(): one closed session → the learner's memory (ADR-016, ADR-017).

State machine (sessions.status):  open → closed → analyzed | analysis_failed
Each attempt is one `analyst_runs` row, written BEFORE the LLM call (it is also the lock).

    too short / too old          → run skipped,  session analyzed      (no LLM call)
    budget refused / deferred    → run deferred, session stays closed  (retried later, free)
    LLM error (timeout, 5xx…)    → run failed,   session closed until attempts are exhausted
    refusal / invalid output ×2  → run failed,   session analysis_failed (deterministic: no loop)
    ok                           → memory replaced in ONE transaction, session analyzed

At most 2 LLM calls per attempt (1 + 1 repair), at most ANALYST_MAX_ATTEMPTS attempts.
All writes go through ctx.bg_db; no transaction is ever held open across an LLM call.
"""

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import structlog

from octavia.agents.analyst import (
    AnalystOutputError,
    AnalystResult,
    SourceMessage,
    analyst_prompt,
    build_analyst_request,
    build_repair_request,
    parse_output,
)
from octavia.context import AppContext
from octavia.llm.errors import BudgetExceeded, LLMError
from octavia.memory import repo_analysis, repo_memory, repo_messages, repo_sessions
from octavia.memory.db import transaction
from octavia.metrics.session_metrics import compute

log = structlog.get_logger()
RAW_OUTPUT_CAP = 20_000


@dataclass(frozen=True)
class AnalysisOutcome:
    session_id: int
    status: str  # ok | skipped | deferred | failed | busy | not_pending | not_found
    reason: str | None = None
    errors: int = 0
    expressions: int = 0
    facts: int = 0
    dropped: dict[str, int] = field(default_factory=dict)
    cost_eur_micros: int = 0
    calls: int = 0


def _db(ctx: AppContext):  # noqa: ANN202 - aiosqlite.Connection
    if ctx.bg_db is None:
        raise RuntimeError("AppContext.bg_db is required for background analysis")
    return ctx.bg_db


async def analyze_session(
    ctx: AppContext, session_id: int, *, force: bool = False
) -> AnalysisOutcome:
    db, now = _db(ctx), ctx.clock.now()
    session = await repo_sessions.get(db, session_id)
    if session is None:
        return AnalysisOutcome(session_id, "not_found")
    if session["status"] == "open":
        if not force:
            return AnalysisOutcome(session_id, "not_pending")
        async with transaction(db):
            await repo_sessions.close_now(db, session_id, now)
        session = await repo_sessions.get(db, session_id)
        assert session is not None
    elif session["status"] != "closed" and not force:
        return AnalysisOutcome(session_id, "not_pending")

    try:
        async with transaction(db):
            run_id = await repo_analysis.claim(db, session_id, force, now)
    except sqlite3.IntegrityError:
        return AnalysisOutcome(session_id, "busy")

    try:
        return await _run(ctx, session, run_id, force)
    except Exception:
        log.exception("analyst.internal_error", session_id=session_id)
        async with transaction(db):
            await repo_analysis.finish(
                db, run_id, ctx.clock.now(), status="failed", reason="internal"
            )
        return AnalysisOutcome(session_id, "failed", "internal")


async def _finish_simple(
    ctx: AppContext,
    session_id: int,
    run_id: int,
    *,
    status: str,
    reason: str,
    session_status: str | None,
    **kw: object,
) -> None:
    db = _db(ctx)
    async with transaction(db):
        await repo_analysis.finish(db, run_id, ctx.clock.now(), status=status, reason=reason, **kw)  # type: ignore[arg-type]
        if session_status:
            await repo_sessions.set_status(db, session_id, session_status)


async def _run(ctx: AppContext, session, run_id: int, force: bool) -> AnalysisOutcome:  # noqa: ANN001
    db, s, now = _db(ctx), ctx.settings, ctx.clock.now()
    sid = int(session["id"])
    rows = await repo_messages.session_messages(db, sid)
    msgs = [SourceMessage(r["id"], r["role"], r["content"], r["created_at"]) for r in rows]
    user_texts = [m.content for m in msgs if m.role == "user"]
    user_words = sum(len(t.split()) for t in user_texts)

    # 1. Not worth a call.
    if len(user_texts) < s.analyst_min_user_messages or user_words < s.analyst_min_user_words:
        async with transaction(db):
            await repo_memory.upsert_metrics(db, sid, run_id, compute(user_texts, None), now)
            await repo_analysis.finish(
                db, run_id, now, status="skipped", reason="too_short", transcript_messages=len(msgs)
            )
            await repo_sessions.set_status(db, sid, "analyzed")
        log.info("analyst.skipped", session_id=sid, reason="too_short")
        return AnalysisOutcome(sid, "skipped", "too_short")
    ended = datetime.fromisoformat(session["ended_at"] or session["last_activity_at"])
    if not force and now - ended > timedelta(days=s.analyst_max_age_days):
        await _finish_simple(
            ctx, sid, run_id, status="skipped", reason="too_old", session_status="analyzed"
        )
        return AnalysisOutcome(sid, "skipped", "too_old")

    # 2. Build the request (memory context excludes what THIS session produced: re-runs).
    facts = await repo_memory.active_facts(db, exclude_session=sid)
    tracked = await repo_memory.tracked_expressions(db, exclude_session=sid)
    session_date = datetime.fromisoformat(session["started_at"]).astimezone(s.tz).date()
    prompt = analyst_prompt()
    req, index, truncated = build_analyst_request(
        msgs,
        facts,
        tracked,
        session_date,
        max_tokens=s.analyst_max_tokens,
        transcript_budget_tokens=s.analyst_transcript_token_budget,
        timeout_s=s.analyst_timeout_s,
        prompt=prompt,
    )
    run_info: dict[str, object] = {
        "prompt_version": prompt.version,
        "transcript_messages": len(msgs),
        "transcript_truncated": truncated,
    }
    calls, cost, raws = 0, 0, []
    result: AnalystResult | None = None
    problem = ""

    # 3. At most two calls: the analysis, then one repair if the output is unusable.
    for attempt_req in (req, None):
        if attempt_req is None:
            if result is not None:
                break
            attempt_req = build_repair_request(req, raws[-1], problem)
        try:
            r = await ctx.gateway.complete(
                attempt_req,
                purpose="analyst",
                role="analyst",
                session_id=sid,
                prompt_version=prompt.version,
                deadline_s=s.analyst_hard_deadline_s,
            )
        except BudgetExceeded:
            await _finish_simple(
                ctx,
                sid,
                run_id,
                status="deferred",
                reason="budget",
                session_status=None,
                call_count=calls,
                cost_eur_micros=cost,
                **run_info,
            )
            log.info("analyst.deferred", session_id=sid)
            return AnalysisOutcome(sid, "deferred", "budget", cost_eur_micros=cost, calls=calls)
        except LLMError as exc:
            attempts = await repo_analysis.counted_attempts(db, sid)
            exhausted = attempts >= s.analyst_max_attempts
            await _finish_simple(
                ctx,
                sid,
                run_id,
                status="failed",
                reason="llm_error",
                session_status="analysis_failed" if exhausted else None,
                error_type=type(exc).__name__,
                call_count=calls,
                cost_eur_micros=cost,
                **run_info,
            )
            log.warning(
                "analyst.llm_error", session_id=sid, error=type(exc).__name__, attempts=attempts
            )
            return AnalysisOutcome(sid, "failed", "llm_error", cost_eur_micros=cost, calls=calls)
        calls += 1
        cost += r.cost_eur_micros
        run_info["model"] = r.spec.model_id
        raws.append(r.response.text)
        if r.response.stop_reason == "refusal":
            await _finish_simple(
                ctx,
                sid,
                run_id,
                status="failed",
                reason="refused",
                session_status="analysis_failed",
                call_count=calls,
                cost_eur_micros=cost,
                raw_output=_raw(raws),
                **run_info,
            )
            return AnalysisOutcome(sid, "failed", "refused", cost_eur_micros=cost, calls=calls)
        try:
            if r.response.stop_reason == "max_tokens":
                raise AnalystOutputError("the output was cut off (max_tokens)")
            result = parse_output(
                r.response.text,
                index,
                known_fact_ids={f.id for f in facts},
                tracked_expression_ids={e.id for e in tracked},
                session_date=session_date,
            )
        except AnalystOutputError as exc:
            problem = str(exc)
            log.warning("analyst.invalid_output", session_id=sid, problem=problem, call=calls)

    if result is None:
        await _finish_simple(
            ctx,
            sid,
            run_id,
            status="failed",
            reason="invalid_output",
            session_status="analysis_failed",
            call_count=calls,
            cost_eur_micros=cost,
            raw_output=_raw(raws),
            **run_info,
        )
        return AnalysisOutcome(sid, "failed", "invalid_output", cost_eur_micros=cost, calls=calls)

    # 4. Store everything at once (all or nothing).
    metrics = compute(
        user_texts, len(result.errors), introduced=len(result.introduced), reused=len(result.reused)
    )
    async with transaction(db):
        await repo_memory.replace_session_memory(db, sid, run_id, result, metrics, now)
        await repo_analysis.finish(
            db,
            run_id,
            ctx.clock.now(),
            status="ok",
            call_count=calls,
            cost_eur_micros=cost,
            items_kept=result.kept,
            items_dropped=result.dropped_total,
            raw_output=_raw(raws),
            **run_info,  # type: ignore[arg-type]
        )
        await repo_sessions.set_status(db, sid, "analyzed")
    log.info(
        "analyst.done",
        session_id=sid,
        errors=len(result.errors),
        expressions=len(result.introduced),
        facts=len(result.facts),
        dropped=result.dropped_total,
        calls=calls,
        cost_eur=cost / 1_000_000,
    )
    log.debug("analyst.dropped_reasons", session_id=sid, reasons=result.dropped)
    return AnalysisOutcome(
        sid,
        "ok",
        errors=len(result.errors),
        expressions=len(result.introduced),
        facts=len(result.facts),
        dropped=result.dropped,
        cost_eur_micros=cost,
        calls=calls,
    )


def _raw(raws: list[str]) -> str:
    return "\n\n----- repair -----\n\n".join(raws)[:RAW_OUTPUT_CAP]


async def forget_session(ctx: AppContext, session_id: int) -> bool:
    """Delete what a session taught the memory, and record it so it is not re-analysed."""
    db = _db(ctx)
    if await repo_sessions.get(db, session_id) is None:
        return False
    try:
        async with transaction(db):
            run_id = await repo_analysis.claim(db, session_id, True, ctx.clock.now())
            await repo_memory.delete_session_memory(db, session_id)
            await repo_analysis.finish(
                db, run_id, ctx.clock.now(), status="skipped", reason="forgotten"
            )
            await repo_sessions.close_now(db, session_id, ctx.clock.now())
            await repo_sessions.set_status(db, session_id, "analyzed")
    except sqlite3.IntegrityError:
        return False
    return True
