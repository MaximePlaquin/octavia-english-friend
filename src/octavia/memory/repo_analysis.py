"""Repository for `analyst_runs`: claiming a session, recording each attempt, finding work.

No function here commits: callers wrap writes in memory.db.transaction() (on bg_db).
"""

from datetime import datetime

import aiosqlite


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


async def claim(db: aiosqlite.Connection, session_id: int, forced: bool, now: datetime) -> int:
    """Insert a 'running' row (= the lock). Raises sqlite3.IntegrityError if already running."""
    cur = await db.execute(
        """
        INSERT INTO analyst_runs (session_id, attempt, status, forced, started_at)
        VALUES (?, (SELECT COALESCE(MAX(attempt), 0) + 1 FROM analyst_runs WHERE session_id = ?),
                'running', ?, ?)
        """,
        (session_id, session_id, int(forced), _iso(now)),
    )
    assert cur.lastrowid is not None
    return cur.lastrowid


async def finish(
    db: aiosqlite.Connection,
    run_id: int,
    now: datetime,
    *,
    status: str,
    reason: str | None = None,
    error_type: str | None = None,
    model: str | None = None,
    prompt_version: str | None = None,
    call_count: int = 0,
    cost_eur_micros: int = 0,
    transcript_messages: int | None = None,
    transcript_truncated: bool = False,
    items_kept: int | None = None,
    items_dropped: int | None = None,
    raw_output: str | None = None,
) -> None:
    await db.execute(
        """
        UPDATE analyst_runs SET status = ?, reason = ?, error_type = ?, model = ?,
            prompt_version = ?, call_count = ?, cost_eur_micros = ?, transcript_messages = ?,
            transcript_truncated = ?, items_kept = ?, items_dropped = ?, raw_output = ?,
            finished_at = ?
        WHERE id = ?
        """,
        (
            status,
            reason,
            error_type,
            model,
            prompt_version,
            call_count,
            cost_eur_micros,
            transcript_messages,
            int(transcript_truncated),
            items_kept,
            items_dropped,
            raw_output,
            _iso(now),
            run_id,
        ),
    )


async def counted_attempts(db: aiosqlite.Connection, session_id: int) -> int:
    """Attempts that count against ANALYST_MAX_ATTEMPTS (budget deferrals don't)."""
    async with db.execute(
        "SELECT COUNT(*) FROM analyst_runs WHERE session_id = ? AND status <> 'deferred'",
        (session_id,),
    ) as cur:
        row = await cur.fetchone()
    return int(row[0]) if row else 0


async def next_pending(
    db: aiosqlite.Connection, limit: int, max_attempts: int, retry_cutoff: datetime
) -> list[int]:
    """Closed sessions to analyse: attempts left, nothing running, no recent failure (back-off)."""
    async with db.execute(
        """
        SELECT s.id FROM sessions s
        WHERE s.status = 'closed'
          AND (SELECT COUNT(*) FROM analyst_runs r
               WHERE r.session_id = s.id AND r.status <> 'deferred') < ?
          AND NOT EXISTS (SELECT 1 FROM analyst_runs r WHERE r.session_id = s.id
                          AND (r.status = 'running' OR r.finished_at > ?))
        ORDER BY s.ended_at LIMIT ?
        """,
        (max_attempts, _iso(retry_cutoff), limit),
    ) as cur:
        return [int(r[0]) for r in await cur.fetchall()]


async def mark_abandoned(db: aiosqlite.Connection, older_than: datetime, now: datetime) -> int:
    """'running' rows left by a crash or a shutdown mid-call. They still count as attempts."""
    cur = await db.execute(
        "UPDATE analyst_runs SET status = 'failed', reason = 'abandoned', finished_at = ? "
        "WHERE status = 'running' AND started_at < ?",
        (_iso(now), _iso(older_than)),
    )
    return cur.rowcount


async def fail_exhausted(db: aiosqlite.Connection, max_attempts: int) -> int:
    cur = await db.execute(
        """
        UPDATE sessions SET status = 'analysis_failed'
        WHERE status = 'closed'
          AND (SELECT COUNT(*) FROM analyst_runs r
               WHERE r.session_id = sessions.id AND r.status <> 'deferred') >= ?
          AND NOT EXISTS (SELECT 1 FROM analyst_runs r
                          WHERE r.session_id = sessions.id AND r.status = 'running')
        """,
        (max_attempts,),
    )
    return cur.rowcount


async def last_runs(db: aiosqlite.Connection, limit: int = 5) -> list[aiosqlite.Row]:
    async with db.execute(
        "SELECT id, session_id, attempt, status, reason, call_count, cost_eur_micros, "
        "items_kept, items_dropped, finished_at FROM analyst_runs ORDER BY id DESC LIMIT ?",
        (limit,),
    ) as cur:
        return list(await cur.fetchall())
