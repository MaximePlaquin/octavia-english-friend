"""Repository for `messages`."""

from typing import Literal

import aiosqlite

from octavia.memory.db import utc_now_iso

Role = Literal["user", "assistant"]
InputType = Literal["text", "voice"]


def count_words(text: str) -> int:
    return len(text.split())


async def add_message(
    db: aiosqlite.Connection,
    role: Role,
    content: str,
    input_type: InputType = "text",
    telegram_message_id: int | None = None,
) -> int:
    cursor = await db.execute(
        """
        INSERT INTO messages
            (role, content, input_type, telegram_message_id, word_count, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (role, content, input_type, telegram_message_id, count_words(content), utc_now_iso()),
    )
    await db.commit()
    assert cursor.lastrowid is not None
    return cursor.lastrowid


async def count_messages(db: aiosqlite.Connection) -> int:
    async with db.execute("SELECT COUNT(*) FROM messages") as cursor:
        row = await cursor.fetchone()
    return int(row[0]) if row else 0
