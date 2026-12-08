from datetime import timedelta

import aiosqlite

from octavia.bot.handlers import format_uptime
from octavia.memory import repo_messages, repo_updates


async def test_update_is_processed_only_once(db: aiosqlite.Connection) -> None:
    assert await repo_updates.mark_processed(db, 1001) is True
    assert await repo_updates.mark_processed(db, 1001) is False
    assert await repo_updates.mark_processed(db, 1002) is True


async def test_add_and_count_messages(db: aiosqlite.Connection) -> None:
    await repo_messages.add_message(db, "user", "I have seen a great movie yesterday")
    await repo_messages.add_message(db, "assistant", "(echo) …", telegram_message_id=5)
    assert await repo_messages.count_messages(db) == 2

    async with db.execute("SELECT role, word_count FROM messages ORDER BY id") as cur:
        rows = [tuple(r) for r in await cur.fetchall()]
    assert rows == [("user", 7), ("assistant", 2)]


async def test_role_is_constrained(db: aiosqlite.Connection) -> None:
    try:
        await repo_messages.add_message(db, "system", "nope")  # type: ignore[arg-type]
    except aiosqlite.IntegrityError:
        return
    raise AssertionError("CHECK constraint on role should have rejected 'system'")


def test_format_uptime() -> None:
    assert format_uptime(timedelta(seconds=75)) == "1m 15s"
    assert format_uptime(timedelta(hours=2, minutes=5)) == "2h 5m"
    assert format_uptime(timedelta(days=1, hours=3)) == "1d 3h 0m"
