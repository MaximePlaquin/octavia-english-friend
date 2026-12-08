"""Repository for `processed_updates` (idempotency of Telegram updates)."""

import aiosqlite

from octavia.memory.db import utc_now_iso


async def mark_processed(db: aiosqlite.Connection, update_id: int) -> bool:
    """Record an update id. Returns True if it is new, False if already seen.

    `INSERT OR IGNORE` + rowcount is atomic: even two concurrent calls with the same
    id cannot both get True.
    """
    cursor = await db.execute(
        "INSERT OR IGNORE INTO processed_updates (update_id, received_at) VALUES (?, ?)",
        (update_id, utc_now_iso()),
    )
    await db.commit()
    return cursor.rowcount == 1
