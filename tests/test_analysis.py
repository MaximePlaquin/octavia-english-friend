"""analyze_session(): state machine, guardrails, idempotency (FakeProvider, temp DB)."""

import json

import pytest

from octavia.core.analysis import analyze_session, forget_session
from octavia.llm.errors import LLMTimeout
from octavia.memory import repo_memory, repo_messages, repo_sessions

USER = [
    "Hey! Yesterday I have go to a meetup about AI agents.",
    "I am agree with you, it depends of the team really.",
    "I have a job interview next Tuesday with a startup in Brooklyn.",
]
OCTAVIA = [
    "Oh fun! What was the best talk?",
    "Totally, the team is everything. You'll hit the ground running there.",
    "Good luck! Let's touch base after it?",
]
VALID = {
    "errors": [
        {
            "msg": "L1",
            "category": "tense",
            "original": "Yesterday I have go",
            "corrected": "Yesterday I went",
            "explanation_fr": "Passé daté : went.",
        },
        {
            "msg": "L2",
            "category": "calque",
            "original": "I am agree",
            "corrected": "I agree",
            "explanation_fr": "On ne dit pas « je suis d'accord » mot à mot.",
        },
    ],
    "expressions_introduced": [
        {
            "msg": "O2",
            "expression": "hit the ground running",
            "excerpt": "hit the ground running",
            "meaning_fr": "être opérationnel tout de suite",
        }
    ],
    "expressions_reused": [],
    "facts": [
        {
            "op": "new",
            "id": None,
            "fact": "Has a job interview with a Brooklyn startup.",
            "follow_up_on": "2026-12-16",
        }
    ],
}


async def seed(db, clock, user=USER, octavia=OCTAVIA, channel="cli") -> int:
    sid = await repo_sessions.open_session(db, channel, clock.now())
    for u, o in zip(user, octavia, strict=False):
        await repo_messages.add_message(db, "user", u, session_id=sid)
        await repo_messages.add_message(db, "assistant", o, session_id=sid)
    await repo_sessions.close_session(db, sid, clock.now().isoformat(timespec="seconds"))
    return sid


async def count(db, table: str) -> int:
    async with db.execute(f"SELECT COUNT(*) FROM {table}") as cur:  # noqa: S608 - test only
        return (await cur.fetchone())[0]


async def session_status(db, sid: int) -> str:
    return (await repo_sessions.get(db, sid))["status"]


async def runs(db) -> list:
    async with db.execute("SELECT * FROM analyst_runs ORDER BY id") as cur:
        return list(await cur.fetchall())


async def _spend(db, micros: int) -> None:
    await db.execute(
        "INSERT INTO llm_calls (created_at, purpose, provider, model, status, cost_usd_micros,"
        " usd_to_eur, cost_eur_micros) VALUES ('2026-12-08T09:00:00+00:00', 'tutor', 'fake',"
        " 'x', 'ok', ?, 1, ?)",
        (micros, micros),
    )
    await db.commit()


async def test_valid_output_is_stored(ctx, db, fake, clock) -> None:
    sid = await seed(db, clock)
    fake.replies = [json.dumps(VALID)]
    out = await analyze_session(ctx, sid)
    assert (out.status, out.errors, out.expressions, out.facts, out.calls) == ("ok", 2, 1, 1, 1)
    assert await session_status(db, sid) == "analyzed"
    assert await count(db, "error_occurrences") == 2 and await count(db, "personal_facts") == 1
    r = (await runs(db))[0]
    assert r["status"] == "ok" and r["items_kept"] == 4 and r["call_count"] == 1
    async with db.execute("SELECT purpose, role FROM llm_calls") as cur:
        assert [tuple(x) for x in await cur.fetchall()] == [("analyst", "analyst")]
    m = (await repo_memory.recent_metrics(db))[0]
    assert m["error_count"] == 2 and m["user_words"] > 15 and m["french_share"] == 0


async def test_invalid_then_valid_uses_one_repair(ctx, db, fake, clock) -> None:
    sid = await seed(db, clock)
    fake.replies = ["Sure! Here you go: {oops", json.dumps(VALID)]
    out = await analyze_session(ctx, sid)
    assert out.status == "ok" and out.calls == 2 and len(fake.requests) == 2
    repair = fake.requests[1][0]
    assert [m.role for m in repair.messages] == ["user", "assistant", "user"]


async def test_invalid_twice_fails_for_good(ctx, db, fake, clock) -> None:
    sid = await seed(db, clock)
    fake.replies = ["nope"]
    out = await analyze_session(ctx, sid)
    assert (out.status, out.reason, out.calls) == ("failed", "invalid_output", 2)
    assert await session_status(db, sid) == "analysis_failed"
    assert (await runs(db))[0]["raw_output"].startswith("nope")


async def test_hallucinations_are_dropped(ctx, db, fake, clock) -> None:
    sid = await seed(db, clock)
    bad = dict(
        VALID,
        errors=[
            *VALID["errors"],
            {
                "msg": "L1",
                "category": "tense",
                "original": "I goed to Paris",
                "corrected": "I went to Paris",
                "explanation_fr": "x",
            },
            {
                "msg": "L1",
                "category": "spelling",
                "original": "Yesterday I have go",
                "corrected": "Yesterday I went",
                "explanation_fr": "x",
            },
        ],
    )
    fake.replies = [json.dumps(bad)]
    out = await analyze_session(ctx, sid)
    assert out.status == "ok" and out.errors == 2
    assert out.dropped == {"error_excerpt_not_found": 1, "error_schema": 1}
    assert (await runs(db))[0]["items_dropped"] == 2


async def test_tiny_session_is_skipped_without_a_call(ctx, db, fake, clock) -> None:
    sid = await seed(db, clock, user=["hi"], octavia=["Hey!"])
    out = await analyze_session(ctx, sid)
    assert (out.status, out.reason) == ("skipped", "too_short") and fake.requests == []
    assert await session_status(db, sid) == "analyzed"
    assert (await repo_memory.recent_metrics(db))[0]["error_count"] is None


async def test_forced_rerun_is_idempotent(ctx, db, fake, clock) -> None:
    sid = await seed(db, clock)
    fake.replies = [json.dumps(VALID)]
    await analyze_session(ctx, sid)
    tables = [
        "error_occurrences",
        "expressions",
        "expression_uses",
        "personal_facts",
        "session_metrics",
    ]
    before = [await count(db, t) for t in tables]
    assert (await analyze_session(ctx, sid)).status == "not_pending"  # already analysed
    out = await analyze_session(ctx, sid, force=True)
    assert out.status == "ok" and [await count(db, t) for t in tables] == before
    assert [r["attempt"] for r in await runs(db)] == [1, 2]


async def test_budget_refusal_defers_for_free(ctx, db, fake, clock, settings) -> None:
    sid = await seed(db, clock)
    await _spend(db, int(settings.budget_daily_eur * 1_000_000))
    out = await analyze_session(ctx, sid)
    assert (out.status, out.reason) == ("deferred", "budget") and fake.requests == []
    assert await session_status(db, sid) == "closed"


async def test_degraded_zone_defers(ctx, db, fake, clock, settings) -> None:
    sid = await seed(db, clock)
    await _spend(db, int(0.85 * settings.budget_daily_eur * 1_000_000))
    assert (await analyze_session(ctx, sid)).status == "deferred" and fake.requests == []


async def test_llm_errors_until_attempts_are_exhausted(ctx, db, fake, clock, settings) -> None:
    sid = await seed(db, clock)
    fake.error = LLMTimeout("slow")
    for i in range(settings.analyst_max_attempts):
        out = await analyze_session(ctx, sid, force=i > 0)
        assert (out.status, out.reason) == ("failed", "llm_error")
    assert await session_status(db, sid) == "analysis_failed"


async def test_refusal_is_terminal(ctx, db, fake, clock) -> None:
    sid = await seed(db, clock)
    fake._stop_reason = "refusal"
    out = await analyze_session(ctx, sid)
    assert out.reason == "refused" and await session_status(db, sid) == "analysis_failed"


async def test_second_claim_is_busy(ctx, db, bg_db, clock) -> None:
    sid = await seed(db, clock)
    await bg_db.execute(
        "INSERT INTO analyst_runs (session_id, attempt, status, started_at) "
        "VALUES (?, 1, 'running', 'x')",
        (sid,),
    )
    await bg_db.commit()
    assert (await analyze_session(ctx, sid)).status == "busy"


async def test_too_old_session_is_skipped(ctx, db, fake, clock) -> None:
    sid = await seed(db, clock)
    clock.advance(days=30)
    out = await analyze_session(ctx, sid)
    assert out.reason == "too_old" and fake.requests == []


async def test_failed_write_leaves_nothing_half_done(ctx, db, fake, clock, monkeypatch) -> None:
    sid = await seed(db, clock)
    fake.replies = [json.dumps(VALID)]

    async def boom(*a, **k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(repo_memory, "upsert_metrics", boom)
    out = await analyze_session(ctx, sid)
    assert (out.status, out.reason) == ("failed", "internal")
    assert await count(db, "error_occurrences") == 0 and await count(db, "personal_facts") == 0
    assert await session_status(db, sid) == "closed"


async def test_expression_lifecycle_and_facts(ctx, db, fake, clock) -> None:
    s1 = await seed(db, clock)
    fake.replies = [json.dumps(VALID)]
    await analyze_session(ctx, s1)
    async with db.execute("SELECT id FROM expressions") as cur:
        eid = (await cur.fetchone())[0]
    async with db.execute("SELECT id FROM personal_facts") as cur:
        fid = (await cur.fetchone())[0]

    statuses = []
    for i in range(3):
        sid = await seed(
            db,
            clock,
            user=[
                f"I want to hit the ground running at my new job {i}.",
                "It was so fun today.",
                "The interview went great, I got the offer!",
            ],
        )
        reuse = {
            "expressions_reused": [{"id": eid, "msg": "L1", "excerpt": "hit the ground running"}]
        }
        if i == 0:
            reuse["facts"] = [
                {"op": "update", "id": fid, "fact": "Got a job offer.", "follow_up_on": None}
            ]
        if i == 2:
            reuse["facts"] = [{"op": "retire", "id": fid}]
        fake.replies = [json.dumps(reuse)]
        assert (await analyze_session(ctx, sid)).status == "ok"
        async with db.execute("SELECT status FROM expressions WHERE id = ?", (eid,)) as cur:
            statuses.append((await cur.fetchone())[0])
        if i == 0:
            async with db.execute("SELECT fact FROM personal_facts WHERE id = ?", (fid,)) as cur:
                assert (await cur.fetchone())[0] == "Got a job offer."
    assert statuses == ["practicing", "practicing", "acquired"]
    assert await repo_memory.facts(db) == []  # retired


async def test_forget_removes_the_session_memory(ctx, db, fake, clock) -> None:
    sid = await seed(db, clock)
    fake.replies = [json.dumps(VALID)]
    await analyze_session(ctx, sid)
    assert await forget_session(ctx, sid)
    assert await count(db, "error_occurrences") == 0 and await count(db, "expressions") == 0
    assert await session_status(db, sid) == "analyzed"


@pytest.mark.parametrize("status", ["open"])
async def test_forced_analysis_closes_an_open_session(ctx, db, fake, clock, status) -> None:
    sid = await repo_sessions.open_session(db, "cli", clock.now())
    for u in USER:
        await repo_messages.add_message(db, "user", u, session_id=sid)
    assert (await analyze_session(ctx, sid)).status == "not_pending"
    fake.replies = [json.dumps({"errors": []})]
    assert (await analyze_session(ctx, sid, force=True)).status == "ok"
    assert await session_status(db, sid) == "analyzed"
