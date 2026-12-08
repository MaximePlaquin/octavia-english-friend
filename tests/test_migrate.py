from pathlib import Path

import pytest

from octavia.memory import db as dbmod
from octavia.memory.migrate import Migration, get_schema_version, load_migrations, migrate


def test_migrations_are_numbered_without_gaps() -> None:
    migrations = load_migrations()
    assert [m.version for m in migrations] == list(range(1, len(migrations) + 1))


async def test_migrate_creates_tables_and_is_idempotent(tmp_path: Path) -> None:
    conn = await dbmod.connect(tmp_path / "m.db")
    latest = len(load_migrations())

    assert await migrate(conn) == latest
    assert await migrate(conn) == latest  # second run: nothing to do
    assert await get_schema_version(conn) == latest

    async with conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'") as cur:
        tables = {row[0] for row in await cur.fetchall()}
    assert {"processed_updates", "messages", "sessions", "llm_calls"} <= tables
    assert {"analyst_runs", "error_occurrences", "expressions", "personal_facts"} <= tables
    await conn.close()


async def test_0003_check_constraints(tmp_path: Path) -> None:
    conn = await dbmod.connect(tmp_path / "c.db")
    await migrate(conn)
    await conn.execute(
        "INSERT INTO sessions (channel, started_at, last_activity_at) VALUES ('cli', 'x', 'x')"
    )
    await conn.execute(
        "INSERT INTO analyst_runs (session_id, attempt, status, started_at) "
        "VALUES (1, 1, 'running', 'x')"
    )
    with pytest.raises(Exception):  # noqa: B017 - sqlite IntegrityError
        await conn.execute(
            "INSERT INTO error_occurrences (session_id, run_id, category, original, corrected, "
            "explanation_fr, occurred_at) VALUES (1, 1, 'spelling', 'a', 'b', 'c', 'x')"
        )
    with pytest.raises(Exception):  # noqa: B017
        await conn.execute(
            "INSERT INTO personal_facts (fact, follow_up_on, source_session_id, "
            "updated_session_id, created_at, updated_at) VALUES ('abc', 'tomorrow', 1, 1, 'x', 'x')"
        )
    with pytest.raises(Exception):  # noqa: B017 - only one running analysis per session
        await conn.execute(
            "INSERT INTO analyst_runs (session_id, attempt, status, started_at) "
            "VALUES (1, 2, 'running', 'x')"
        )
    await conn.close()


async def test_0002_applies_on_a_v0_database_with_data(tmp_path: Path) -> None:
    conn = await dbmod.connect(tmp_path / "v0.db")
    await migrate(conn, load_migrations()[:1])  # simulate a V0 database
    await conn.execute(
        "INSERT INTO messages (role, content, created_at) VALUES ('user', 'hi', '2026-12-01')"
    )
    await conn.commit()

    assert await migrate(conn) == len(load_migrations())
    async with conn.execute("SELECT content, session_id FROM messages") as cur:
        assert [tuple(r) for r in await cur.fetchall()] == [("hi", None)]
    await conn.close()


async def test_failed_migration_is_rolled_back(tmp_path: Path) -> None:
    conn = await dbmod.connect(tmp_path / "bad.db")
    bad = [
        Migration(1, "0001_ok.sql", "CREATE TABLE a (id INTEGER);"),
        Migration(2, "0002_bad.sql", "CREATE TABLE b (id INTEGER); THIS IS NOT SQL;"),
    ]
    with pytest.raises(Exception):  # noqa: B017 - any sqlite error is fine here
        await migrate(conn, bad)

    # Version 1 applied, version 2 fully rolled back (table b must not exist).
    assert await get_schema_version(conn) == 1
    async with conn.execute("SELECT name FROM sqlite_master WHERE name = 'b'") as cur:
        assert await cur.fetchone() is None
    await conn.close()
