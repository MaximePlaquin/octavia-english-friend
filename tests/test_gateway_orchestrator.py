"""Gateway (budget + accounting), sessions, orchestrator, Telegram split, architecture rule."""

import ast
from pathlib import Path

import pytest

from octavia.bot.send import split_for_telegram
from octavia.core import orchestrator
from octavia.core.orchestrator import cut_at_last_sentence, handle_user_text
from octavia.core.sessions import get_or_open_session
from octavia.evals.bakeoff import aggregate, anonymize, load_scenarios
from octavia.llm.errors import BudgetExceeded, LLMTimeout
from octavia.llm.types import ChatMessage, ChatRequest, ModelSpec
from octavia.memory import repo_llm_calls

REQ = ChatRequest("persona", (ChatMessage("user", "hi"),), 100)


async def _rows(db) -> list:
    async with db.execute("SELECT * FROM llm_calls ORDER BY id") as cur:
        return list(await cur.fetchall())


# --- gateway -----------------------------------------------------------------
async def test_gateway_records_successful_call(gateway, db) -> None:
    result = await gateway.complete(REQ, purpose="tutor", role="tutor")
    rows = await _rows(db)
    assert len(rows) == 1 and rows[0]["status"] == "ok" and rows[0]["model"] == "good-1"
    assert rows[0]["cost_eur_micros"] == result.cost_eur_micros > 0


async def test_gateway_switches_to_degraded_model(gateway, db, settings) -> None:
    await _spend(db, int(0.85 * settings.budget_daily_eur * 1_000_000))
    result = await gateway.complete(REQ, purpose="tutor", role="tutor")
    assert result.role == "degraded" and result.spec.alias == "cheap"


async def test_gateway_defers_analyst_in_degraded_zone(gateway, db, fake, settings) -> None:
    await _spend(db, int(0.85 * settings.budget_daily_eur * 1_000_000))
    with pytest.raises(BudgetExceeded):
        await gateway.complete(REQ, purpose="analyst", role="analyst")
    assert fake.requests == []  # the remaining budget is kept for the conversation


async def test_fake_provider_scripted_replies(fake) -> None:
    fake.replies = ["first", "second"]
    spec = ModelSpec("x", "fake", "x-1", 1, 1)
    texts = [(await fake.complete(REQ, spec)).text for _ in range(3)]
    assert texts == ["first", "second", "second"]  # the last scripted reply repeats


async def test_gateway_refuses_over_cap_without_calling(gateway, db, fake, settings) -> None:
    await _spend(db, int(settings.budget_daily_eur * 1_000_000))
    with pytest.raises(BudgetExceeded):
        await gateway.complete(REQ, purpose="tutor", role="tutor")
    assert fake.requests == []  # zero provider calls


async def test_gateway_records_failures_with_pessimistic_cost(gateway, db, fake) -> None:
    fake.error = LLMTimeout("boom")
    with pytest.raises(LLMTimeout):
        await gateway.complete(REQ, purpose="tutor", role="tutor")
    row = (await _rows(db))[-1]
    assert row["status"] == "error" and row["error_type"] == "LLMTimeout"
    assert row["cost_is_estimate"] == 1 and row["cost_eur_micros"] > 0


async def _spend(db, eur_micros: int) -> None:
    await db.execute(
        "INSERT INTO llm_calls (created_at, purpose, provider, model, status, usd_to_eur, "
        "cost_eur_micros) VALUES ('2026-12-08T09:00:00+00:00', 'tutor', 'fake', 'm', 'ok', 1, ?)",
        (eur_micros,),
    )
    await db.commit()


async def test_spent_sums_only_the_window(gateway, db) -> None:
    await _spend(db, 100)
    await db.execute(
        "INSERT INTO llm_calls (created_at, purpose, provider, model, status, usd_to_eur, "
        "cost_eur_micros) VALUES ('2026-11-30T09:00:00+00:00', 'tutor', 'fake', 'm', 'ok', 1, 999)"
    )
    await db.commit()
    assert await gateway.spent() == (100, 100)
    assert await repo_llm_calls.last_call(db) is not None


# --- sessions ----------------------------------------------------------------
async def test_session_reused_then_renewed_after_idle(db, clock) -> None:
    first = await get_or_open_session(db, "cli", clock.now(), idle_minutes=20)
    clock.advance(minutes=19)
    assert await get_or_open_session(db, "cli", clock.now(), 20) == first
    from octavia.memory import repo_sessions

    await repo_sessions.touch(db, first, clock.now())
    clock.advance(minutes=21)
    second = await get_or_open_session(db, "cli", clock.now(), 20)
    assert second != first
    async with db.execute("SELECT status FROM sessions WHERE id = ?", (first,)) as cur:
        assert (await cur.fetchone())["status"] == "closed"


async def test_channels_have_separate_sessions(db, clock) -> None:
    a = await get_or_open_session(db, "cli", clock.now(), 20)
    b = await get_or_open_session(db, "telegram", clock.now(), 20)
    assert a != b


# --- orchestrator ------------------------------------------------------------
async def test_orchestrator_happy_path_stores_history(ctx, fake, db) -> None:
    r1 = await handle_user_text(ctx, "Yesterday I have go to a meetup", "cli")
    r2 = await handle_user_text(ctx, "It was about AI agents", "cli")
    assert r1.status == r2.status == "ok" and r1.session_id == r2.session_id
    second_request = fake.requests[1][0]
    assert [m.role for m in second_request.messages] == ["user", "assistant", "user"]
    async with db.execute(
        "SELECT COUNT(*) FROM messages WHERE session_id = ?", (r1.session_id,)
    ) as cur:
        assert (await cur.fetchone())[0] == 4


async def test_orchestrator_budget_exhausted(ctx, db, settings) -> None:
    await _spend(db, int(settings.budget_daily_eur * 1_000_000))
    reply = await handle_user_text(ctx, "hello", "cli")
    assert reply.status == "budget" and reply.text == orchestrator.BUDGET_REPLY


async def test_orchestrator_refusal_and_errors(ctx, fake) -> None:
    fake._stop_reason = "refusal"
    assert (await handle_user_text(ctx, "hi", "cli")).text == orchestrator.REFUSAL_REPLY
    fake._stop_reason, fake.error = "end", LLMTimeout("x")
    assert (await handle_user_text(ctx, "hi", "cli")).status == "error"


def test_cut_at_last_sentence() -> None:
    assert cut_at_last_sentence("Hi there! I love NYC. And the coff") == "Hi there! I love NYC."
    assert cut_at_last_sentence("no punctuation at all") == "no punctuation at all…"


# --- Telegram split ----------------------------------------------------------
def test_split_for_telegram() -> None:
    text = ("Sentence number one. " * 400).strip()
    chunks = split_for_telegram(text, limit=500)
    assert all(len(c) <= 500 for c in chunks)
    assert "".join(chunks) == text
    assert split_for_telegram("short") == ["short"]


# --- bake-off helpers --------------------------------------------------------
def test_anonymize_is_deterministic_and_varies_per_scenario() -> None:
    aliases = ["a", "b", "c", "d"]
    assert anonymize(aliases, 7, "s1") == anonymize(aliases, 7, "s1")
    maps = {tuple(anonymize(aliases, 7, f"s{i}").values()) for i in range(10)}
    assert len(maps) > 1
    assert set(anonymize(aliases, 7, "s1")) == {"A", "B", "C", "D"}


def test_scenarios_file_is_valid() -> None:
    scenarios = load_scenarios()
    assert len(scenarios) >= 4
    for s in scenarios:
        assert s.turns[0].role == "user" and s.turns[-1].role == "user"


def test_aggregate_scores() -> None:
    outputs = {
        "scenarios": {
            "s1": {
                "mapping": {"A": "m1", "B": "m2"},
                "replies": {
                    "m1": {"text": "Hi there. Cool!", "latency_ms": 100, "cost_eur_micros": 10},
                    "m2": {"text": "Yo.", "latency_ms": 300, "cost_eur_micros": 30},
                },
            }
        }
    }
    scores = {
        "s1": {"scores": {"A": {"natural": 5, "persona": 4}, "B": {"natural": 2}}, "favourite": "A"}
    }
    agg = aggregate(outputs, scores)
    assert agg["m1"]["overall"] == 4.5 and agg["m1"]["favourites"] == 1
    assert agg["m2"]["overall"] == 2 and agg["m1"]["mean_sentences"] == 2


# --- architecture rule ---------------------------------------------------------
def test_core_never_imports_telegram() -> None:
    for path in Path("src/octavia/core").glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else []
            )
            assert not any(n.split(".")[0] == "telegram" for n in names), path


# --- V1c: memory block -------------------------------------------------------------
async def test_memory_block_is_frozen_per_session(ctx, fake, db, clock) -> None:
    await handle_user_text(ctx, "Hello there", "cli")
    first = fake.requests[-1][0].system_volatile
    assert first and first.startswith("# What you remember about them")
    # New memory appears mid-session: the block must NOT change until the next session.
    await db.execute(
        "INSERT INTO personal_facts (fact, source_session_id, updated_session_id, created_at, "
        "updated_at) VALUES ('Loves climbing.', 1, 1, 'x', 'x')"
    )
    await db.commit()
    await handle_user_text(ctx, "Still me", "cli")
    assert fake.requests[-1][0].system_volatile == first
    clock.advance(minutes=60)  # idle → new session → recomputed
    await handle_user_text(ctx, "Back!", "cli")
    assert "Loves climbing." in fake.requests[-1][0].system_volatile


async def test_memory_can_be_disabled(ctx, fake) -> None:
    ctx.settings = ctx.settings.model_copy(update={"memory_enabled": False})
    await handle_user_text(ctx, "Hello there", "cli")
    assert fake.requests[-1][0].system_volatile is None
