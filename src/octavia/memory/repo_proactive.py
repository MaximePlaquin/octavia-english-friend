"""Repository for proactive messages and chat-side preferences (migration 0006)."""

from datetime import date, datetime

import aiosqlite


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


async def claim(
    db: aiosqlite.Connection, key: str, job: str, local_date: date, now: datetime
) -> int | None:
    """Reserve today's send BEFORE composing it. None: already claimed (by us or another run)."""
    async with db.execute(
        "INSERT INTO proactive_sends (dedupe_key, job, local_date, created_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT DO NOTHING RETURNING id",
        (key, job, local_date.isoformat(), _iso(now)),
    ) as cur:
        row = await cur.fetchone()
    await db.commit()
    return int(row[0]) if row else None


async def set_content(
    db: aiosqlite.Connection, send_id: int, kind: str, target: str | None, text: str, source: str
) -> None:
    await db.execute(
        "UPDATE proactive_sends SET content_kind = ?, target = ?, text = ?, text_source = ? "
        "WHERE id = ?",
        (kind, target, text, source, send_id),
    )
    await db.commit()


async def mark_sent(
    db: aiosqlite.Connection,
    send_id: int,
    text: str,
    telegram_message_id: int | None,
    now: datetime,
) -> int:
    """Store Octavia's message (no session yet: attached when the user replies) + mark sent."""
    await db.execute("BEGIN IMMEDIATE")
    try:
        cur = await db.execute(
            "INSERT INTO messages (role, content, input_type, telegram_message_id, word_count, "
            "created_at, session_id) VALUES ('assistant', ?, 'text', ?, ?, ?, NULL)",
            (text, telegram_message_id, len(text.split()), _iso(now)),
        )
        message_id = cur.lastrowid
        await db.execute(
            "UPDATE proactive_sends SET status = 'sent', message_id = ?, telegram_message_id = ?, "
            "sent_at = ? WHERE id = ?",
            (message_id, telegram_message_id, _iso(now), send_id),
        )
        await db.commit()
    except BaseException:
        await db.rollback()
        raise
    assert message_id is not None
    return message_id


async def mark_failed(db: aiosqlite.Connection, send_id: int, error_type: str) -> None:
    await db.execute(
        "UPDATE proactive_sends SET status = 'failed', error_type = ? WHERE id = ?",
        (error_type, send_id),
    )
    await db.commit()


async def abandon_stale(db: aiosqlite.Connection, cutoff: datetime) -> int:
    cur = await db.execute(
        "UPDATE proactive_sends SET status = 'abandoned' WHERE status = 'pending' "
        "AND created_at < ?",
        (_iso(cutoff),),
    )
    await db.commit()
    return cur.rowcount


async def recent(db: aiosqlite.Connection, since: date) -> list[aiosqlite.Row]:
    async with db.execute(
        "SELECT * FROM proactive_sends WHERE local_date >= ? ORDER BY local_date",
        (since.isoformat(),),
    ) as cur:
        return list(await cur.fetchall())


async def last_practice_at(db: aiosqlite.Connection) -> datetime | None:
    """Last time the user practised on Telegram: a message or a drill attempt (not the CLI)."""
    async with db.execute(
        "SELECT MAX(t) FROM ("
        " SELECT MAX(m.created_at) AS t FROM messages m JOIN sessions s ON s.id = m.session_id"
        "  WHERE m.role = 'user' AND s.channel = 'telegram'"
        " UNION ALL"
        " SELECT MAX(a.created_at) FROM pronunciation_attempts a"
        "  JOIN pronunciation_drills d ON d.id = a.drill_id WHERE d.channel = 'telegram')"
    ) as cur:
        row = await cur.fetchone()
    return datetime.fromisoformat(row[0]) if row and row[0] else None


async def latest_unattached_opener(
    db: aiosqlite.Connection, cutoff: datetime
) -> aiosqlite.Row | None:
    async with db.execute(
        "SELECT * FROM proactive_sends WHERE status = 'sent' AND attached_session_id IS NULL "
        "AND message_id IS NOT NULL AND sent_at >= ? ORDER BY sent_at DESC LIMIT 1",
        (_iso(cutoff),),
    ) as cur:
        return await cur.fetchone()


async def attach_opener(
    db: aiosqlite.Connection, send_id: int, message_id: int, session_id: int
) -> None:
    await db.execute("UPDATE messages SET session_id = ? WHERE id = ?", (session_id, message_id))
    await db.execute(
        "UPDATE proactive_sends SET attached_session_id = ? WHERE id = ?", (session_id, send_id)
    )
    await db.commit()


async def get_prefs(db: aiosqlite.Connection) -> dict[str, str]:
    async with db.execute("SELECT key, value FROM app_prefs") as cur:
        return {r[0]: r[1] for r in await cur.fetchall()}


async def set_pref(db: aiosqlite.Connection, key: str, value: str | None, now: datetime) -> None:
    if value is None:
        await db.execute("DELETE FROM app_prefs WHERE key = ?", (key,))
    else:
        await db.execute(
            "INSERT INTO app_prefs (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at",
            (key, value, _iso(now)),
        )
    await db.commit()


async def week_activity(db: aiosqlite.Connection, since: datetime) -> dict[str, object]:
    """Raw numbers for the weekly review (Telegram + CLI: it is all practice)."""
    out: dict[str, object] = {}
    async with db.execute(
        "SELECT m.created_at FROM messages m WHERE m.role = 'user' AND m.created_at >= ?",
        (_iso(since),),
    ) as cur:
        out["user_message_times"] = [datetime.fromisoformat(r[0]) for r in await cur.fetchall()]
    async with db.execute(
        "SELECT COUNT(DISTINCT session_id), COALESCE(SUM(word_count), 0) FROM messages "
        "WHERE role = 'user' AND created_at >= ? AND session_id IS NOT NULL",
        (_iso(since),),
    ) as cur:
        row = await cur.fetchone()
        out["sessions"], out["words"] = (int(row[0]), int(row[1])) if row else (0, 0)
    async with db.execute(
        "SELECT sm.errors_per_100_words FROM session_metrics sm JOIN sessions s "
        "ON s.id = sm.session_id WHERE s.started_at >= ? AND sm.errors_per_100_words IS NOT NULL "
        "ORDER BY s.started_at",
        (_iso(since),),
    ) as cur:
        out["error_rates"] = [float(r[0]) for r in await cur.fetchall()]
    async with db.execute(
        "SELECT kind, COUNT(*) FROM expression_uses u JOIN sessions s ON s.id = u.session_id "
        "WHERE s.started_at >= ? GROUP BY kind",
        (_iso(since),),
    ) as cur:
        out["expression_uses"] = {r[0]: int(r[1]) for r in await cur.fetchall()}
    async with db.execute(
        "SELECT COUNT(*), AVG(score) FROM pronunciation_attempts "
        "WHERE outcome = 'assessed' AND created_at >= ?",
        (_iso(since),),
    ) as cur:
        row = await cur.fetchone()
        out["pron_tries"], out["pron_avg"] = (int(row[0]), row[1]) if row else (0, None)
    return out
