import json

from octavia.core.analysis import analyze_session
from octavia.core.memory_view import load_snapshot, render_report, render_summary
from octavia.core.tokens import estimate_tokens
from tests.test_analysis import VALID, seed


async def test_snapshot_report_and_summary(ctx, db, fake, clock, settings) -> None:
    sid = await seed(db, clock)
    fake.replies = [json.dumps(VALID)]
    await analyze_session(ctx, sid)
    snap = await load_snapshot(db, clock.now(), settings)
    assert {w.category for w in snap.weaknesses} == {"tense", "calque"}
    report = render_report(snap)
    assert "hit the ground running" in report and "Brooklyn" in report
    summary = render_summary(snap)
    assert "recurring mistakes" in summary and "hit the ground running" in summary
    assert "2026-12-16" in summary  # follow-up date kept, no other timestamp
    assert estimate_tokens(render_summary(snap, max_tokens=30)) <= 30


async def test_empty_memory(ctx, db, clock, settings) -> None:
    snap = await load_snapshot(db, clock.now(), settings)
    assert "(none yet)" in render_report(snap) and render_summary(snap) == ""


async def test_session_memory_block_due_and_upcoming(ctx, db, fake, clock, settings) -> None:
    from datetime import date

    from octavia.core.memory_view import render_session_memory

    sid = await seed(db, clock)
    fake.replies = [json.dumps(VALID)]  # follow_up_on 2026-12-16
    await analyze_session(ctx, sid)
    snap = await load_snapshot(db, clock.now(), settings)
    before = render_session_memory(snap, date(2026, 12, 8))
    assert before.startswith("# What you remember about them\nToday is Tuesday 2026-12-08.")
    assert "(coming up on Dec 16)" in before
    assert "(due now: ask how it went)" in render_session_memory(snap, date(2026, 12, 16))
    assert render_session_memory(snap, date(2026, 12, 8)) == before  # deterministic
    assert estimate_tokens(before) <= 230


async def test_empty_session_memory_and_stats(ctx, db, clock, settings) -> None:
    from octavia.core.memory_view import render_session_memory, render_stats

    snap = await load_snapshot(db, clock.now(), settings)
    assert "getting to know each other" in render_session_memory(snap, clock.now().date())
    stats = render_stats(snap, 1000, 5000, settings)
    assert "not enough data" in stats and "0.001 € today" in stats


async def test_stats_with_data(ctx, db, fake, clock, settings) -> None:
    from octavia.core.memory_view import render_stats

    for _ in range(2):
        sid = await seed(db, clock)
        fake.replies = [json.dumps(VALID)]
        await analyze_session(ctx, sid)
    stats = render_stats(await load_snapshot(db, clock.now(), settings), 0, 0, settings)
    assert "• tense" in stats and "1 new" in stats and "(steady)" in stats
