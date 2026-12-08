from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite
import pytest

from octavia.config import Settings
from octavia.context import AppContext
from octavia.core.clock import FixedClock
from octavia.core.llm_gateway import LLMGateway
from octavia.llm.providers.fake import FakeProvider
from octavia.llm.registry import Registry, parse_registry
from octavia.memory import db as dbmod
from octavia.memory.migrate import migrate

FAKE_REGISTRY = {
    "providers": {"fake": {"kind": "fake"}},
    "models": {
        # 1 µ$ per token in / 10 µ$ per token out: easy arithmetic in tests.
        "good": {
            "provider": "fake",
            "model_id": "good-1",
            "input_usd_per_mtok": 1.0,
            "output_usd_per_mtok": 10.0,
        },
        "cheap": {
            "provider": "fake",
            "model_id": "cheap-1",
            "input_usd_per_mtok": 0.1,
            "output_usd_per_mtok": 0.5,
        },
    },
    "roles": {"tutor": "good", "degraded": "cheap", "analyst": "good"},
    "bakeoff": {"candidates": ["good", "cheap"]},
}


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[aiosqlite.Connection]:
    """A fresh, fully migrated SQLite database in a temp folder (no shared state)."""
    conn = await dbmod.connect(tmp_path / "test.db")
    await migrate(conn)
    yield conn
    await conn.close()


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {"telegram_bot_token": "123:abc", "allowed_user_id": 42}
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.fixture
async def bg_db(tmp_path: Path, db) -> AsyncIterator[aiosqlite.Connection]:
    """A second connection on the same temp DB, like the app's background connection."""
    conn = await dbmod.connect(tmp_path / "test.db")
    yield conn
    await conn.close()


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def registry() -> Registry:
    return parse_registry(FAKE_REGISTRY)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(datetime(2026, 12, 8, 10, 0, tzinfo=UTC))


@pytest.fixture
def fake() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def gateway(db, registry, fake, settings, clock) -> LLMGateway:
    return LLMGateway(db, registry, {"fake": fake}, settings, clock)


@pytest.fixture
def ctx(settings, db, bg_db, gateway, clock) -> AppContext:
    return AppContext(settings=settings, db=db, gateway=gateway, clock=clock, bg_db=bg_db)
