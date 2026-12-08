"""Pricing, registry, budget policy, tokens, history trimming, prompt loading."""

import re
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from octavia.agents.tutor import build_tutor_request
from octavia.core import budget
from octavia.core.history import trim_history
from octavia.core.tokens import estimate_tokens
from octavia.llm import pricing
from octavia.llm.registry import RegistryError, load_registry, parse_registry
from octavia.llm.types import ChatMessage, ChatRequest, ModelSpec, Usage
from octavia.prompts.loader import load_prompt
from tests.conftest import FAKE_REGISTRY

SONNET = ModelSpec("s", "anthropic", "claude-sonnet-5-5", 2.0, 10.0, 0.10, 2.50)


# --- pricing ---------------------------------------------------------------
def test_cost_in_micro_dollars() -> None:
    usage = Usage(
        input_tokens=1000, output_tokens=200, cache_read_tokens=1500, cache_write_tokens=100
    )
    # 1000×2 + 200×10 + 1500×0.1 + 100×2.5 = 2000 + 2000 + 150 + 250 µ$
    assert pricing.cost_usd_micros(usage, SONNET) == 4400
    assert pricing.to_eur_micros(4400, 0.92) == 4048
    assert pricing.micros_to_eur(1_500_000) == 1.5


def test_cost_rounds_up() -> None:
    assert pricing.cost_usd_micros(Usage(input_tokens=1), ModelSpec("x", "p", "m", 0.1, 0)) == 1


# --- registry --------------------------------------------------------------
def test_registry_roles_and_lookup() -> None:
    reg = parse_registry(FAKE_REGISTRY)
    assert reg.for_role("tutor").alias == "good"
    with pytest.raises(KeyError):
        reg.model("nope")


@pytest.mark.parametrize(
    "patch",
    [
        {"roles": {"tutor": "missing"}},
        {"roles": {"boss": "good"}},
        {"bakeoff": {"candidates": ["ghost"]}},
        {"providers": {"fake": {"kind": "smoke-signals"}}},
    ],
)
def test_registry_rejects_inconsistent_config(patch: dict) -> None:
    with pytest.raises(RegistryError):
        parse_registry({**FAKE_REGISTRY, **patch})


def test_committed_models_toml_is_valid() -> None:
    reg = load_registry(Path("config/models.toml"))
    assert reg.for_role("tutor") and reg.for_role("degraded")
    assert all(a in reg.models for a in reg.bakeoff_candidates)


# --- budget ----------------------------------------------------------------
CAPS = budget.Caps.from_eur(daily=1.0, monthly=15.0, ratio=0.8)


@pytest.mark.parametrize(
    ("day", "month", "worst", "expected"),
    [
        (0, 0, 10_000, "allow"),
        (800_000, 0, 10_000, "degrade"),  # 80 % of the daily cap
        (0, 12_000_000, 10_000, "degrade"),  # 80 % of the monthly cap
        (995_000, 0, 10_000, "refuse"),  # spent + worst case > daily cap
        (0, 14_995_000, 10_000, "refuse"),
    ],
)
def test_budget_decide(day: int, month: int, worst: int, expected: str) -> None:
    assert budget.decide(day, month, worst, CAPS) == expected


def test_day_and_month_bounds_use_local_time() -> None:
    paris = ZoneInfo("Europe/Paris")
    # 23:30 UTC on Dec 31 is already Jan 1 in Paris.
    now = datetime(2026, 12, 31, 23, 30, tzinfo=UTC)
    start, end = budget.month_bounds(now, paris)
    assert (start.year, start.month) == (2027, 1) and (end.year, end.month) == (2027, 2)
    d_start, d_end = budget.day_bounds(now, paris)
    assert d_start.day == 1 and d_start.month == 1 and (d_end - d_start).days == 1


# --- tokens & history ------------------------------------------------------
def test_estimate_tokens_is_conservative_and_monotonic() -> None:
    assert estimate_tokens("") == 0
    assert estimate_tokens("hello world") >= 3  # real tokenizers: ~2
    assert estimate_tokens("a" * 100) <= estimate_tokens("a" * 101)


def _conv(n: int) -> list[ChatMessage]:
    return [ChatMessage("user" if i % 2 == 0 else "assistant", "x" * 90) for i in range(n)]


def test_trim_history_fits_budget_and_starts_with_user() -> None:
    msgs = _conv(41)  # ends with a user message
    kept = trim_history(msgs, budget_tokens=300)
    assert kept[-1] is msgs[-1]
    assert kept[0].role == "user"
    assert sum(estimate_tokens(m.content) + 4 for m in kept) <= 300


def test_trim_history_cuts_in_steps_so_the_prefix_is_stable() -> None:
    """The start of the history must only move at chunk boundaries (cache-friendly)."""
    starts = [n - len(trim_history(_conv(n), budget_tokens=600)) for n in range(41, 81, 2)]
    changes = sum(1 for a, b in zip(starts, starts[1:], strict=False) if a != b)
    assert changes <= len(starts) // 2  # most turns keep exactly the same prefix
    assert all(s % 6 == 0 for s in starts)


def test_trim_history_keeps_current_message_even_if_too_big() -> None:
    msgs = [ChatMessage("user", "x" * 10_000)]
    assert trim_history(msgs, budget_tokens=10) == msgs


# --- prompt & request ------------------------------------------------------
def test_frozen_v1_prompt_is_the_adr013_prompt() -> None:
    # The A/B baseline must be byte-identical to the prompt that won the bake-off (ADR-013).
    assert load_prompt("tutor_system_v1").version == "b4a4fec02ed3"


def test_tutor_prompt_contract() -> None:
    text = load_prompt("tutor_system").text
    # Haiku only caches a prefix above a minimum size; ~665 words (≈1,290 tokens) is known to work.
    assert len(text.split()) >= 600
    # The bake-off checks parse this exact marker.
    assert '💡 A native would say: "' in text


def test_prompt_has_stable_version_and_no_dates() -> None:
    p = load_prompt("tutor_system")
    assert len(p.version) == 12 and p.version == load_prompt("tutor_system").version
    assert "Octavia" in p.text
    assert not re.search(r"\b20\d\d-\d\d-\d\d\b", p.text)  # no timestamps: cache killer


def test_build_tutor_request_appends_user_turn() -> None:
    req = build_tutor_request(
        [("user", "hi"), ("assistant", "hey!")],
        "how are you?",
        max_tokens=300,
        history_budget_tokens=1500,
    )
    assert req.messages[-1] == ChatMessage("user", "how are you?")
    assert req.system_stable == load_prompt("tutor_system").text


def test_request_must_end_with_user() -> None:
    with pytest.raises(ValueError):
        ChatRequest("sys", (ChatMessage("assistant", "prefill"),), 10)
