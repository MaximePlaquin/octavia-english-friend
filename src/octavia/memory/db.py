"""SQLite connection management.

We use aiosqlite: same API as the stdlib `sqlite3`, but each call runs in a background
thread so the asyncio event loop (and therefore the bot) is never blocked by disk I/O.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite


async def connect(path: Path) -> aiosqlite.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = await aiosqlite.connect(path)
    db.row_factory = aiosqlite.Row  # rows behave like dicts: row["content"]
    # WAL: readers don't block the writer (useful once the scheduler runs alongside the bot).
    await db.execute("PRAGMA journal_mode = WAL")
    # SQLite does NOT enforce foreign keys unless asked to, per connection.
    await db.execute("PRAGMA foreign_keys = ON")
    # Wait up to 5s instead of failing immediately if the DB is momentarily locked.
    await db.execute("PRAGMA busy_timeout = 5000")
    return db


@asynccontextmanager
async def transaction(db: aiosqlite.Connection) -> AsyncIterator[None]:
    """All-or-nothing writes. BEGIN IMMEDIATE takes the write lock up front (no deadlock
    upgrade later). Use only on a connection nobody else writes on concurrently (bg_db),
    and NEVER await an LLM call inside: the lock would block the bot."""
    await db.execute("BEGIN IMMEDIATE")
    try:
        yield
        await db.commit()
    except BaseException:
        await db.rollback()
        raise


def utc_now_iso() -> str:
    """All timestamps are stored as UTC ISO-8601 text (sortable, unambiguous)."""
    return datetime.now(UTC).isoformat(timespec="seconds")
