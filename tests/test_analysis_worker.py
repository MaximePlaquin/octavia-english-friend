"""The background worker: closing idle sessions, picking work, surviving errors, stopping."""

import asyncio
import json

from octavia.core import analysis_worker
from octavia.core.analysis_worker import AnalysisWorker, sweep_once
from octavia.memory import repo_messages, repo_sessions

USER = [
    "Yesterday I have go to a meetup about agents.",
    "It was very interesting for me.",
    "I want to go again next month with my team.",
]


async def open_with_messages(db, clock) -> int:
    sid = await repo_sessions.open_session(db, "telegram", clock.now())
    for u in USER:
        await repo_messages.add_message(db, "user", u, session_id=sid)
    return sid


async def status(db, sid) -> str:
    return (await repo_sessions.get(db, sid))["status"]


async def test_sweep_closes_after_idle_plus_grace_then_analyses(ctx, db, fake, clock) -> None:
    fake.replies = [json.dumps({"errors": []})]
    sid = await open_with_messages(db, clock)
    clock.advance(minutes=20, seconds=30)
    assert await sweep_once(ctx) == [] and await status(db, sid) == "open"
    clock.advance(seconds=61)
    outcomes = await sweep_once(ctx)
    assert [o.status for o in outcomes] == ["ok"] and await status(db, sid) == "analyzed"


async def test_backoff_and_per_sweep_limit(ctx, db, fake, clock, settings) -> None:
    sids = [
        await open_with_messages(db, clock) for _ in range(settings.analyst_sessions_per_sweep + 1)
    ]
    clock.advance(minutes=30)
    fake.error = RuntimeError("provider exploded")  # not an LLMError → internal failure
    first = await sweep_once(ctx)
    assert len(first) == settings.analyst_sessions_per_sweep
    assert {o.reason for o in first} == {"internal"}
    fake.error = None
    fake.replies = [json.dumps({"errors": []})]
    second = await sweep_once(ctx)  # failed ones are in back-off: only the last one
    assert [o.session_id for o in second] == [sids[-1]]
    clock.advance(minutes=settings.analyst_retry_minutes + 1)
    assert len(await sweep_once(ctx)) == settings.analyst_sessions_per_sweep


async def test_stale_running_rows_become_abandoned(ctx, db, bg_db, clock) -> None:
    sid = await open_with_messages(db, clock)
    await bg_db.execute(
        "INSERT INTO analyst_runs (session_id, attempt, status, started_at) VALUES (?, 1, "
        "'running', ?)",
        (sid, clock.now().isoformat(timespec="seconds")),
    )
    await bg_db.commit()
    clock.advance(minutes=11)
    await sweep_once(ctx)
    async with db.execute("SELECT status, reason FROM analyst_runs WHERE attempt = 1") as cur:
        assert tuple(await cur.fetchone()) == ("failed", "abandoned")


async def test_loop_survives_errors_kick_and_stop(ctx, monkeypatch) -> None:
    calls = []

    async def flaky(_ctx):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return []

    monkeypatch.setattr(analysis_worker, "sweep_once", flaky)
    worker = AnalysisWorker(ctx, interval_s=3600)
    worker.start()
    await asyncio.sleep(0.01)
    worker.kick()  # wakes it long before the 1 h interval
    await asyncio.sleep(0.01)
    assert len(calls) == 2  # survived the first exception
    await asyncio.wait_for(worker.stop(), 1)
    assert worker._task is not None and worker._task.done()
