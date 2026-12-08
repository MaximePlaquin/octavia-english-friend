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
    session_id: int | None = None,
) -> int:
    cursor = await db.execute(
        """
        INSERT INTO messages
            (role, content, input_type, telegram_message_id, word_count, created_at, session_id)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            role,
            content,
            input_type,
            telegram_message_id,
            count_words(content),
            utc_now_iso(),
            session_id,
        ),
    )
    await db.commit()
    assert cursor.lastrowid is not None
    return cursor.lastrowid


async def count_messages(db: aiosqlite.Connection) -> int:
    async with db.execute("SELECT COUNT(*) FROM messages") as cursor:
        row = await cursor.fetchone()
    return int(row[0]) if row else 0


async def session_history(
    db: aiosqlite.Connection, session_id: int, limit: int = 60
) -> list[tuple[str, str]]:
    """The last `limit` (role, content) pairs of a session, oldest first."""
    async with db.execute(
        """
        SELECT role, content FROM (
            SELECT id, role, content FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT ?
        ) ORDER BY id
        """,
        (session_id, limit),
    ) as cursor:
        rows = await cursor.fetchall()
    return [(r["role"], r["content"]) for r in rows]


async def session_messages(db: aiosqlite.Connection, session_id: int) -> list[aiosqlite.Row]:
    """Every message of a session (id, role, content, created_at), oldest first."""
    async with db.execute(
        "SELECT id, role, content, created_at FROM messages WHERE session_id = ? ORDER BY id",
        (session_id,),
    ) as cursor:
        return list(await cursor.fetchall())
