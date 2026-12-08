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
    assert {"processed_updates", "messages"} <= tables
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
