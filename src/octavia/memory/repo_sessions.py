"""Repository for `sessions`."""

from datetime import datetime
from typing import Literal

import aiosqlite

Channel = Literal["telegram", "cli"]


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


async def find_open(db: aiosqlite.Connection, channel: Channel) -> aiosqlite.Row | None:
    async with db.execute(
        "SELECT * FROM sessions WHERE channel = ? AND status = 'open' ORDER BY id DESC LIMIT 1",
        (channel,),
    ) as cur:
        return await cur.fetchone()


async def open_session(db: aiosqlite.Connection, channel: Channel, now: datetime) -> int:
    cur = await db.execute(
        "INSERT INTO sessions (channel, started_at, last_activity_at) VALUES (?, ?, ?)",
        (channel, _iso(now), _iso(now)),
    )
    await db.commit()
    assert cur.lastrowid is not None
    return cur.lastrowid


async def close_session(db: aiosqlite.Connection, session_id: int, ended_at: str) -> None:
    await db.execute(
        "UPDATE sessions SET status = 'closed', ended_at = ? WHERE id = ? AND status = 'open'",
        (ended_at, session_id),
    )
    await db.commit()


async def touch(db: aiosqlite.Connection, session_id: int, now: datetime) -> None:
    await db.execute(
        "UPDATE sessions SET last_activity_at = ? WHERE id = ?", (_iso(now), session_id)
    )
    await db.commit()


# --- V1b (analyst). Functions below do NOT commit: call them inside memory.db.transaction().
async def get(db: aiosqlite.Connection, session_id: int) -> aiosqlite.Row | None:
    async with db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)) as cur:
        return await cur.fetchone()


async def last_for_channel(db: aiosqlite.Connection, channel: Channel) -> aiosqlite.Row | None:
    async with db.execute(
        "SELECT * FROM sessions WHERE channel = ? ORDER BY id DESC LIMIT 1", (channel,)
    ) as cur:
        return await cur.fetchone()


async def close_idle(db: aiosqlite.Connection, cutoff: datetime) -> int:
    """Close every open session idle since before `cutoff` (one atomic statement)."""
    cur = await db.execute(
        "UPDATE sessions SET status = 'closed', ended_at = last_activity_at "
        "WHERE status = 'open' AND last_activity_at < ?",
        (_iso(cutoff),),
    )
    return cur.rowcount


async def close_now(db: aiosqlite.Connection, session_id: int, now: datetime) -> None:
    await db.execute(
        "UPDATE sessions SET status = 'closed', ended_at = ? WHERE id = ? AND status = 'open'",
        (_iso(now), session_id),
    )


async def set_status(db: aiosqlite.Connection, session_id: int, status: str) -> None:
    await db.execute("UPDATE sessions SET status = ? WHERE id = ?", (status, session_id))


# --- V1c: the memory block, frozen per session (committed on the main connection) ---
async def get_memory_block(db: aiosqlite.Connection, session_id: int) -> str | None:
    async with db.execute("SELECT memory_block FROM sessions WHERE id = ?", (session_id,)) as cur:
        row = await cur.fetchone()
    return row[0] if row else None


async def set_memory_block(db: aiosqlite.Connection, session_id: int, text: str) -> None:
    await db.execute("UPDATE sessions SET memory_block = ? WHERE id = ?", (text, session_id))
    await db.commit()
