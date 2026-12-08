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
