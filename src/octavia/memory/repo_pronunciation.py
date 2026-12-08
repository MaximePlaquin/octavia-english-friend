"""Repository for the pronunciation drill tables (migration 0005).

Single-statement writes commit; record_attempt() does NOT: call it inside transaction().
"""

from collections.abc import Iterable
from datetime import datetime

import aiosqlite

from octavia.memory.repo_sessions import Channel
from octavia.pronunciation.types import Assessment, SoundKey


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


async def get_active(db: aiosqlite.Connection, channel: Channel) -> aiosqlite.Row | None:
    async with db.execute(
        "SELECT * FROM pronunciation_drills WHERE channel = ? AND status = 'active'", (channel,)
    ) as cur:
        return await cur.fetchone()


async def start_drill(
    db: aiosqlite.Connection,
    channel: Channel,
    sentence_id: str,
    round_size: int,
    requested_sound: str | None,
    now: datetime,
) -> int:
    cur = await db.execute(
        "INSERT INTO pronunciation_drills (channel, requested_sound, sentence_id, round_size, "
        "started_at, last_activity_at) VALUES (?, ?, ?, ?, ?, ?)",
        (channel, requested_sound, sentence_id, round_size, _iso(now), _iso(now)),
    )
    await db.commit()
    assert cur.lastrowid is not None
    return cur.lastrowid


async def update_drill(
    db: aiosqlite.Connection,
    drill_id: int,
    now: datetime,
    *,
    sentence_id: str,
    item_index: int,
    tries_on_item: int,
    misreads_on_item: int,
    commit: bool = True,
) -> None:
    await db.execute(
        "UPDATE pronunciation_drills SET sentence_id = ?, item_index = ?, tries_on_item = ?, "
        "misreads_on_item = ?, last_activity_at = ? WHERE id = ?",
        (sentence_id, item_index, tries_on_item, misreads_on_item, _iso(now), drill_id),
    )
    if commit:
        await db.commit()


async def end_drill(
    db: aiosqlite.Connection,
    drill_id: int,
    status: str,
    reason: str,
    now: datetime,
    *,
    commit: bool = True,
) -> None:
    await db.execute(
        "UPDATE pronunciation_drills SET status = ?, end_reason = ?, ended_at = ? "
        "WHERE id = ? AND status = 'active'",
        (status, reason, _iso(now), drill_id),
    )
    if commit:
        await db.commit()


async def expire_stale(db: aiosqlite.Connection, cutoff: datetime, now: datetime) -> int:
    cur = await db.execute(
        "UPDATE pronunciation_drills SET status = 'expired', end_reason = 'ttl', ended_at = ? "
        "WHERE status = 'active' AND last_activity_at < ?",
        (_iso(now), _iso(cutoff)),
    )
    await db.commit()
    return cur.rowcount


async def record_attempt(
    db: aiosqlite.Connection,
    drill: aiosqlite.Row,
    sentence_text: str,
    try_no: int,
    outcome: str,
    now: datetime,
    *,
    similarity: float | None = None,
    transcript: str | None = None,
    assessment: Assessment | None = None,
    audio_s: float | None = None,
    model: str | None = None,
    analysis_ms: int | None = None,
) -> int:
    a = assessment
    cur = await db.execute(
        "INSERT INTO pronunciation_attempts (drill_id, sentence_id, sentence_text, item_index, "
        "try_no, outcome, score, passed, similarity, expected_phones, heard_phones, transcript, "
        "audio_s, model, analysis_ms, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            drill["id"],
            drill["sentence_id"],
            sentence_text,
            drill["item_index"],
            try_no,
            outcome,
            a.score if a else None,
            int(a.passed) if a else None,
            similarity,
            a.expected_str if a else None,
            a.heard_str if a else None,
            transcript,
            audio_s,
            model,
            analysis_ms,
            _iso(now),
        ),
    )
    assert cur.lastrowid is not None
    if a:
        reported = {(i.confusion.key, i.word) for i in a.issues}
        await db.executemany(
            "INSERT INTO pronunciation_sound_results "
            "(attempt_id, sound, word, ok, heard, reported, occurred_at) VALUES (?,?,?,?,?,?,?)",
            [
                (
                    cur.lastrowid,
                    c.sound,
                    c.word,
                    int(c.ok),
                    c.heard,
                    int((c.sound, c.word) in reported),
                    _iso(now),
                )
                for c in a.checks
            ],
        )
    return cur.lastrowid


async def sound_events(
    db: aiosqlite.Connection, since: datetime
) -> list[tuple[SoundKey, bool, datetime]]:
    async with db.execute(
        "SELECT sound, ok, occurred_at FROM pronunciation_sound_results WHERE occurred_at >= ?",
        (_iso(since),),
    ) as cur:
        rows = await cur.fetchall()
    return [(r[0], bool(r[1]), datetime.fromisoformat(r[2])) for r in rows]


async def recent_sentence_ids(db: aiosqlite.Connection, limit: int = 10) -> list[str]:
    async with db.execute(
        "SELECT sentence_id FROM pronunciation_attempts GROUP BY sentence_id "
        "ORDER BY MAX(id) DESC LIMIT ?",
        (limit,),
    ) as cur:
        return [r[0] for r in await cur.fetchall()]


async def drill_item_scores(db: aiosqlite.Connection, drill_id: int) -> list[float]:
    """Best assessed score per item of a drill."""
    async with db.execute(
        "SELECT MAX(score) FROM pronunciation_attempts WHERE drill_id = ? AND outcome = 'assessed' "
        "GROUP BY item_index ORDER BY item_index",
        (drill_id,),
    ) as cur:
        return [r[0] for r in await cur.fetchall() if r[0] is not None]


async def drill_reported_sounds(db: aiosqlite.Connection, drill_id: int) -> list[SoundKey]:
    async with db.execute(
        "SELECT DISTINCT r.sound FROM pronunciation_sound_results r "
        "JOIN pronunciation_attempts a ON a.id = r.attempt_id "
        "WHERE a.drill_id = ? AND r.reported = 1 ORDER BY r.sound",
        (drill_id,),
    ) as cur:
        return [r[0] for r in await cur.fetchall()]


async def attempt_stats(db: aiosqlite.Connection, since: datetime) -> tuple[int, float | None]:
    async with db.execute(
        "SELECT COUNT(*), AVG(score) FROM pronunciation_attempts "
        "WHERE outcome = 'assessed' AND created_at >= ?",
        (_iso(since),),
    ) as cur:
        row = await cur.fetchone()
    assert row is not None
    return int(row[0]), row[1]


async def last_attempt(db: aiosqlite.Connection) -> aiosqlite.Row | None:
    async with db.execute("SELECT * FROM pronunciation_attempts ORDER BY id DESC LIMIT 1") as cur:
        return await cur.fetchone()


def opportunities(events: Iterable[tuple[SoundKey, bool, datetime]]) -> dict[SoundKey, int]:
    out: dict[SoundKey, int] = {}
    for sound, _, _ in events:
        out[sound] = out.get(sound, 0) + 1
    return out
