from collections.abc import AsyncIterator
from pathlib import Path

import aiosqlite
import pytest

from octavia.memory import db as dbmod
from octavia.memory.migrate import migrate


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[aiosqlite.Connection]:
    """A fresh, fully migrated SQLite database in a temp folder (no shared state)."""
    conn = await dbmod.connect(tmp_path / "test.db")
    await migrate(conn)
    yield conn
    await conn.close()
