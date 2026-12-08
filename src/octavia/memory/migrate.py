"""Minimal schema migration runner (no external tool).

- Migrations are numbered SQL files: `migrations/0001_init.sql`, `0002_…sql`, …
- The DB remembers the last applied number in `PRAGMA user_version` (an integer
  stored in the SQLite file header).
- At startup we apply, in order, every file whose number is above that version,
  each one inside its own transaction together with the version bump:
  either the whole migration is applied, or nothing is.

Rule: never edit a migration that has already been applied; add a new file instead.
"""

import re
from dataclasses import dataclass
from importlib import resources

import aiosqlite
import structlog

log = structlog.get_logger()

_FILENAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str


def load_migrations() -> list[Migration]:
    folder = resources.files("octavia.memory") / "migrations"
    migrations = []
    for entry in folder.iterdir():
        match = _FILENAME.match(entry.name)
        if match:
            migrations.append(Migration(int(match[1]), entry.name, entry.read_text("utf-8")))
    migrations.sort(key=lambda m: m.version)

    versions = [m.version for m in migrations]
    if versions != list(range(1, len(versions) + 1)):
        raise RuntimeError(f"migrations must be numbered 1..N without gaps, got {versions}")
    return migrations


async def get_schema_version(db: aiosqlite.Connection) -> int:
    async with db.execute("PRAGMA user_version") as cursor:
        row = await cursor.fetchone()
    return int(row[0]) if row else 0


async def migrate(db: aiosqlite.Connection, migrations: list[Migration] | None = None) -> int:
    """Apply pending migrations. Idempotent: running it twice changes nothing."""
    migrations = load_migrations() if migrations is None else migrations
    current = await get_schema_version(db)

    for m in migrations:
        if m.version <= current:
            continue
        log.info("db.migration.applying", version=m.version, name=m.name)
        try:
            # One script = one transaction: schema changes + version bump together.
            await db.executescript(f"BEGIN;\n{m.sql}\nPRAGMA user_version = {m.version};\nCOMMIT;")
        except Exception:
            await db.rollback()
            log.exception("db.migration.failed", version=m.version, name=m.name)
            raise
        current = m.version

    return current
