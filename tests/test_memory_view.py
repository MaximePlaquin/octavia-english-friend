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
