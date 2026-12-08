from datetime import UTC, datetime, timedelta

import pytest

from octavia.core.orchestrator import handle_user_text
from octavia.core.proactive_worker import (
    SendBlocked,
    SendFailed,
    nudge_command,
    run_proactive_once,
)
from octavia.memory import repo_proactive
from octavia.memory.migrate import load_migrations, migrate

# Thursday 2030-03-14, 19:05 in Paris (UTC+1). Far from the real date on purpose:
# messages.created_at uses the real clock, so real messages are always "long ago".
AT = datetime(2030, 3, 14, 18, 5, tzinfo=UTC)


class FakeSender:
    def __init__(self, error: Exception | None = None) -> None:
        self.texts: list[str] = []
        self.error = error

    async def send_text(self, text: str) -> int | None:
        if self.error:
            raise self.error
        self.texts.append(text)
        return 1000 + len(self.texts)


@pytest.fixture
def pctx(ctx, clock, fake):
    clock._at = AT
    fake.replies = ["Hey you! What's been the best part of your Thursday so far? 😊"]
    return ctx


async def test_sends_once_even_after_a_restart(pctx, fake) -> None:
    sender = FakeSender()
    assert (await run_proactive_once(pctx, sender)).startswith("sent daily")
    assert sender.texts == ["Hey you! What's been the best part of your Thursday so far? 😊"]
    assert await run_proactive_once(pctx, sender) == "already handled today"
    assert await run_proactive_once(pctx, FakeSender()) == "already handled today"  # "restart"
    req = fake.requests[0][0]
    assert "What you remember about them" in (req.system_volatile or "")
    assert "texting them first" in (req.system_volatile or "")
    async with pctx.db.execute("SELECT purpose FROM llm_calls") as cur:
        assert [r[0] for r in await cur.fetchall()] == ["proactive"]
    async with pctx.db.execute("SELECT session_id FROM messages") as cur:
        assert [r[0] for r in await cur.fetchall()] == [None]


async def test_bad_llm_output_or_budget_falls_back_to_template(pctx, fake) -> None:
    fake.replies = ["Hey! I just checked my notes. How are you?"]
    assert (await run_proactive_once(pctx, FakeSender())).endswith("(template)")


async def test_degraded_zone_uses_template_without_a_call(pctx, fake) -> None:
    micros = int(0.85 * pctx.settings.budget_daily_eur * 1_000_000)
    await pctx.db.execute(
        "INSERT INTO llm_calls (created_at, purpose, provider, model, status, cost_usd_micros,"
        " usd_to_eur, cost_eur_micros) VALUES (?, 'tutor', 'fake', 'x', 'ok', ?, 1, ?)",
        ((AT - timedelta(hours=1)).isoformat(), micros, micros),
    )
    await pctx.db.commit()
    assert (await run_proactive_once(pctx, FakeSender())).endswith("(template)")
    assert fake.requests == []


async def test_blocked_pauses_and_failure_is_not_retried(pctx, clock) -> None:
    assert await run_proactive_once(pctx, FakeSender(SendBlocked("403"))) == "blocked"
    prefs = await repo_proactive.get_prefs(pctx.db)
    assert prefs["nudge_enabled"] == "0" and prefs["nudge_paused_reason"] == "blocked"
    assert "off (you blocked me" in await nudge_command(pctx, "")
    assert "on, around 19:00" in await nudge_command(pctx, "on")
    clock.advance(days=1)
    assert await run_proactive_once(pctx, FakeSender(SendFailed("timeout"))) == "send failed"
    assert await run_proactive_once(pctx, FakeSender()) == "already handled today"


async def test_stale_pending_is_abandoned_not_resent(pctx, clock) -> None:
    await repo_proactive.claim(pctx.db, "daily:2030-03-14", "daily", AT.date(), AT)
    clock.advance(minutes=11)
    assert await run_proactive_once(pctx, FakeSender()) == "already handled today"
    rows = await repo_proactive.recent(pctx.db, AT.date())
    assert rows[0]["status"] == "abandoned"


async def test_reply_hours_later_continues_from_the_opener(pctx, clock, fake) -> None:
    await run_proactive_once(pctx, FakeSender())
    clock.advance(hours=2)
    fake.replies = ["Ha, love that! Tell me more?"]
    await handle_user_text(pctx, "My best part was a long walk", "telegram")
    req = fake.requests[-1][0]
    assert [m.role for m in req.messages] == ["user", "assistant", "user"]
    assert req.messages[1].content.startswith("Hey you!")
    # Attached once only: the next session doesn't get it again.
    clock.advance(hours=1)
    await handle_user_text(pctx, "Another thing", "telegram")
    assert [m.role for m in fake.requests[-1][0].messages] == ["user"]


async def test_opener_not_attached_after_the_reply_window_or_on_cli(pctx, clock, fake) -> None:
    await run_proactive_once(pctx, FakeSender())
    clock.advance(hours=1)
    await handle_user_text(pctx, "hello from the terminal", "cli")
    assert [m.role for m in fake.requests[-1][0].messages] == ["user"]
    clock.advance(hours=13)
    await handle_user_text(pctx, "hello", "telegram")
    assert [m.role for m in fake.requests[-1][0].messages] == ["user"]


async def test_nudge_command_time_and_off(pctx) -> None:
    assert "18:30" in await nudge_command(pctx, "18:30")
    assert (await repo_proactive.get_prefs(pctx.db))["nudge_time"] == "18:30"
    assert "Pick a time" in await nudge_command(pctx, "03:00")
    assert "won't text you" in await nudge_command(pctx, "off")


async def test_migration_keeps_llm_calls_and_allows_proactive(tmp_path) -> None:
    from octavia.memory import db as dbmod

    conn = await dbmod.connect(tmp_path / "m.db")
    migs = load_migrations()
    await migrate(conn, [m for m in migs if m.version < 6])
    await conn.execute(
        "INSERT INTO llm_calls (created_at, purpose, provider, model, status, usd_to_eur) "
        "VALUES ('2026-01-01', 'tutor', 'p', 'm', 'ok', 1.0)"
    )
    await conn.commit()
    assert await migrate(conn) == len(migs)
    await conn.execute(
        "INSERT INTO llm_calls (created_at, purpose, provider, model, status, usd_to_eur) "
        "VALUES ('2026-01-02', 'proactive', 'p', 'm', 'ok', 1.0)"
    )
    async with conn.execute("SELECT purpose FROM llm_calls ORDER BY id") as cur:
        assert [r[0] for r in await cur.fetchall()] == ["tutor", "proactive"]
    await conn.close()


async def test_last_practice_ignores_cli(pctx) -> None:
    await handle_user_text(pctx, "hi", "cli")
    assert await repo_proactive.last_practice_at(pctx.db) is None
    await handle_user_text(pctx, "hi", "telegram")
    last = await repo_proactive.last_practice_at(pctx.db)
    assert last is not None and last < AT - timedelta(days=1)
