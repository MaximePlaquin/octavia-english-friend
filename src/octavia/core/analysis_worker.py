"""Background analysis worker: a plain asyncio task, no scheduler dependency (ADR-015).

Every ANALYST_SWEEP_SECONDS (or right away after kick()):
  1. close sessions idle for SESSION_IDLE_MINUTES + 1 min of grace;
  2. turn 'running' runs older than 10 min into failed/abandoned (crash, shutdown mid-call);
  3. give up on sessions that used all their attempts (analysis_failed);
  4. analyse up to ANALYST_SESSIONS_PER_SWEEP closed sessions, one at a time.
All state lives in SQLite, so nothing is lost on restart.
"""

import asyncio
import contextlib
from datetime import timedelta

import structlog

from octavia.context import AppContext
from octavia.core.analysis import AnalysisOutcome, analyze_session
from octavia.memory import repo_analysis, repo_sessions
from octavia.memory.db import transaction

log = structlog.get_logger()
SESSION_CLOSE_GRACE = timedelta(minutes=1)
STALE_RUN = timedelta(minutes=10)  # > 2 × ANALYST_HARD_DEADLINE_S


async def sweep_once(ctx: AppContext) -> list[AnalysisOutcome]:
    assert ctx.bg_db is not None
    db, s, now = ctx.bg_db, ctx.settings, ctx.clock.now()
    async with transaction(db):
        closed = await repo_sessions.close_idle(
            db, now - timedelta(minutes=s.session_idle_minutes) - SESSION_CLOSE_GRACE
        )
        abandoned = await repo_analysis.mark_abandoned(db, now - STALE_RUN, now)
        exhausted = await repo_analysis.fail_exhausted(db, s.analyst_max_attempts)
    if closed or abandoned or exhausted:
        log.info("analyst.sweep", closed=closed, abandoned=abandoned, exhausted=exhausted)
    pending = await repo_analysis.next_pending(
        db,
        s.analyst_sessions_per_sweep,
        s.analyst_max_attempts,
        now - timedelta(minutes=s.analyst_retry_minutes),
    )
    return [await analyze_session(ctx, sid) for sid in pending]


class AnalysisWorker:
    def __init__(self, ctx: AppContext, *, interval_s: float | None = None) -> None:
        self.ctx = ctx
        self.interval_s = (
            interval_s if interval_s is not None else ctx.settings.analyst_sweep_seconds
        )
        self._wake = asyncio.Event()
        self._stopping = False
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        # Keep a reference: asyncio only keeps weak references to tasks.
        self._task = asyncio.create_task(self._run(), name="analysis-worker")
        log.info("analyst.worker_started", interval_s=self.interval_s)

    def kick(self) -> None:
        """Run the next sweep now (e.g. right after /new)."""
        self._wake.set()

    async def stop(self, timeout_s: float = 5) -> None:
        if self._task is None:
            return
        self._stopping = True
        self._wake.set()
        try:
            await asyncio.wait_for(asyncio.shield(self._task), timeout_s)
        except TimeoutError:
            self._task.cancel()  # mid-analysis: its run becomes 'abandoned' at the next start
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        log.info("analyst.worker_stopped")

    async def _run(self) -> None:
        while not self._stopping:
            try:
                await sweep_once(self.ctx)
            except Exception:  # the loop must never die
                log.exception("analyst.sweep_failed")
            if self._stopping:
                break
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), self.interval_s)
            self._wake.clear()
