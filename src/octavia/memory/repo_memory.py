"""Repository for the learner's memory: errors, expressions, personal facts, session metrics.

Writes are idempotent per session: replace_session_memory() deletes everything the session
produced, then re-inserts it. No function here commits: wrap calls in memory.db.transaction().
"""

from dataclasses import asdict
from datetime import datetime

import aiosqlite

from octavia.agents.analyst import AnalystResult, KnownFact, TrackedExpression
from octavia.metrics.session_metrics import SessionMetrics

ACQUIRED_AFTER_SESSIONS = 3  # reused in 3 different sessions → acquired


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


# ------------------------------------------------------------------ reads for the analyst
async def active_facts(
    db: aiosqlite.Connection, exclude_session: int | None = None, limit: int = 30
) -> list[KnownFact]:
    async with db.execute(
        "SELECT id, fact FROM personal_facts WHERE status = 'active' "
        "AND source_session_id IS NOT ? ORDER BY updated_at DESC LIMIT ?",
        (exclude_session, limit),
    ) as cur:
        return [KnownFact(r["id"], r["fact"]) for r in await cur.fetchall()]


async def tracked_expressions(
    db: aiosqlite.Connection, exclude_session: int | None = None, limit: int = 40
) -> list[TrackedExpression]:
    async with db.execute(
        "SELECT id, expression FROM expressions WHERE status IN ('introduced', 'practicing') "
        "AND first_session_id IS NOT ? ORDER BY updated_at DESC LIMIT ?",
        (exclude_session, limit),
    ) as cur:
        return [TrackedExpression(r["id"], r["expression"]) for r in await cur.fetchall()]


# ------------------------------------------------------------------ writes
async def _delete_session_rows(db: aiosqlite.Connection, session_id: int) -> None:
    await db.execute("DELETE FROM error_occurrences WHERE session_id = ?", (session_id,))
    await db.execute("DELETE FROM expression_uses WHERE session_id = ?", (session_id,))
    await db.execute("DELETE FROM personal_facts WHERE source_session_id = ?", (session_id,))


async def _delete_orphan_expressions(db: aiosqlite.Connection) -> None:
    await db.execute(
        "DELETE FROM expressions WHERE id NOT IN (SELECT expression_id FROM expression_uses)"
    )


async def _recompute_status(db: aiosqlite.Connection, expression_ids: set[int]) -> None:
    for eid in expression_ids:
        await db.execute(
            """
            UPDATE expressions SET status = CASE
                WHEN n >= ? THEN 'acquired' WHEN n >= 1 THEN 'practicing' ELSE 'introduced' END
            FROM (SELECT COUNT(DISTINCT session_id) AS n FROM expression_uses
                  WHERE expression_id = ? AND kind = 'reused')
            WHERE id = ?
            """,
            (ACQUIRED_AFTER_SESSIONS, eid, eid),
        )


async def upsert_metrics(
    db: aiosqlite.Connection, session_id: int, run_id: int, m: SessionMetrics, now: datetime
) -> None:
    v = asdict(m)
    await db.execute(
        """
        INSERT OR REPLACE INTO session_metrics (session_id, run_id, user_messages, user_words,
            error_count, errors_per_100_words, mattr, mattr_window, french_share,
            expressions_introduced, expressions_reused, computed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_id,
            run_id,
            v["user_messages"],
            v["user_words"],
            v["error_count"],
            v["errors_per_100_words"],
            v["mattr"],
            v["mattr_window"],
            v["french_share"],
            v["expressions_introduced"],
            v["expressions_reused"],
            _iso(now),
        ),
    )


async def replace_session_memory(
    db: aiosqlite.Connection,
    session_id: int,
    run_id: int,
    result: AnalystResult,
    metrics: SessionMetrics,
    now: datetime,
) -> None:
    ts = _iso(now)
    await _delete_session_rows(db, session_id)
    for e in result.errors:
        await db.execute(
            "INSERT INTO error_occurrences (session_id, run_id, message_id, category, original, "
            "corrected, explanation_fr, occurred_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                session_id,
                run_id,
                e.message_id,
                e.category,
                e.original,
                e.corrected,
                e.explanation_fr,
                e.occurred_at,
            ),
        )
    touched: set[int] = set()
    for x in result.introduced:
        async with db.execute(
            """
            INSERT INTO expressions (expression, norm, meaning_fr, example, first_session_id,
                                     created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (norm) DO UPDATE SET updated_at = excluded.updated_at
            RETURNING id
            """,
            (x.expression, x.norm, x.meaning_fr, x.excerpt, session_id, ts, ts),
        ) as cur:
            row = await cur.fetchone()
        assert row is not None
        touched.add(row[0])
        await db.execute(
            "INSERT OR IGNORE INTO expression_uses (expression_id, session_id, message_id, kind, "
            "excerpt, used_at) VALUES (?, ?, ?, 'introduced', ?, ?)",
            (row[0], session_id, x.message_id, x.excerpt, x.used_at),
        )
    for r in result.reused:
        await db.execute(
            "INSERT OR IGNORE INTO expression_uses (expression_id, session_id, message_id, kind, "
            "excerpt, used_at) VALUES (?, ?, ?, 'reused', ?, ?)",
            (r.expression_id, session_id, r.message_id, r.excerpt, r.used_at),
        )
        touched.add(r.expression_id)
    await _delete_orphan_expressions(db)
    await _recompute_status(db, touched)
    for f in result.facts:
        if f.op == "new":
            await db.execute(
                "INSERT INTO personal_facts (fact, follow_up_on, source_session_id, "
                "updated_session_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (f.fact, f.follow_up_on, session_id, session_id, ts, ts),
            )
        elif f.op == "update":
            await db.execute(
                "UPDATE personal_facts SET fact = ?, follow_up_on = ?, updated_session_id = ?, "
                "updated_at = ? WHERE id = ? AND status = 'active'",
                (f.fact, f.follow_up_on, session_id, ts, f.id),
            )
        else:
            await db.execute(
                "UPDATE personal_facts SET status = 'retired', updated_session_id = ?, "
                "updated_at = ? WHERE id = ?",
                (session_id, ts, f.id),
            )
    await upsert_metrics(db, session_id, run_id, metrics, now)


async def delete_session_memory(db: aiosqlite.Connection, session_id: int) -> None:
    """/forget: the session's memory disappears (its messages stay)."""
    await _delete_session_rows(db, session_id)
    await db.execute("DELETE FROM session_metrics WHERE session_id = ?", (session_id,))
    await _delete_orphan_expressions(db)
    async with db.execute("SELECT id FROM expressions") as cur:
        ids = {r[0] for r in await cur.fetchall()}
    await _recompute_status(db, ids)


# ------------------------------------------------------------------ reads for views (V1c)
async def error_events(db: aiosqlite.Connection, since: datetime) -> list[tuple[str, datetime]]:
    async with db.execute(
        "SELECT category, occurred_at FROM error_occurrences WHERE occurred_at >= ?",
        (_iso(since),),
    ) as cur:
        return [(r[0], datetime.fromisoformat(r[1])) for r in await cur.fetchall()]


async def latest_error_examples(db: aiosqlite.Connection) -> dict[str, tuple[str, str]]:
    """category → (original, corrected) of its most recent occurrence."""
    async with db.execute(
        "SELECT category, original, corrected FROM error_occurrences e WHERE id = "
        "(SELECT MAX(id) FROM error_occurrences WHERE category = e.category)"
    ) as cur:
        return {r[0]: (r[1], r[2]) for r in await cur.fetchall()}


async def expressions(db: aiosqlite.Connection) -> list[aiosqlite.Row]:
    async with db.execute(
        "SELECT id, expression, meaning_fr, status FROM expressions ORDER BY updated_at DESC"
    ) as cur:
        return list(await cur.fetchall())


async def facts(db: aiosqlite.Connection) -> list[aiosqlite.Row]:
    async with db.execute(
        "SELECT id, fact, follow_up_on FROM personal_facts WHERE status = 'active' "
        "ORDER BY follow_up_on IS NULL, follow_up_on, updated_at DESC"
    ) as cur:
        return list(await cur.fetchall())


async def recent_metrics(db: aiosqlite.Connection, limit: int = 5) -> list[aiosqlite.Row]:
    async with db.execute(
        "SELECT * FROM session_metrics ORDER BY session_id DESC LIMIT ?", (limit,)
    ) as cur:
        return list(await cur.fetchall())
