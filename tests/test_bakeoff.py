"""Bake-off: prompt A/B mode, automatic reply checks, report paths (no network)."""

import json
from pathlib import Path

import pytest

from octavia.evals import bakeoff
from octavia.evals.bakeoff import (
    aggregate,
    load_scenarios,
    parse_prompt_variants,
    render_report,
    reply_checks,
    report_path,
    split_tip,
)

# A real reply from the first manual test (2026-12-08): everything the v2 prompt forbids.
BAD_REPLY = (
    'Glad to hear it! "I\'m good" is what most Americans would say there, since "I is" is a bit '
    "tricky for English speakers to get used to. Did anything good happen today, or are you just "
    "taking it easy? I'm curious what your week looks like?\n\n"
    'Another paragraph.\n\n💡 A native would say: "I\'m good." The "I" always takes "am," and '
    'the contraction "I\'m" is what people use in everyday speech.'
)
GOOD_REPLY = "Glad you're good! I'm on my second coffee already. What's on your plate today?"


def test_reply_checks_flags_the_bad_reply() -> None:
    c = reply_checks(BAD_REPLY)
    assert c["body_flags_correction"] and c["has_tip"]
    assert c["questions"] == 2 and c["paragraphs"] == 2
    assert c["tip_why_words"] > 10


def test_reply_checks_on_a_clean_reply() -> None:
    c = reply_checks(GOOD_REPLY)
    assert not c["body_flags_correction"] and not c["has_tip"]
    assert c["questions"] == 1 and c["paragraphs"] == 1 and c["body_sentences"] == 3


def test_split_tip_handles_no_tip_and_curly_quotes() -> None:
    assert split_tip("Hi there.") == ("Hi there.", None)
    body, tip = split_tip("Nice!\n\n💡 A native would say: “I'm 30.” You are an age.")
    assert body == "Nice!" and tip is not None
    assert (
        reply_checks("Nice!\n\n💡 A native would say: “I'm 30.” You are an age.")["tip_why_words"]
        == 4
    )


def test_parse_prompt_variants() -> None:
    cands = parse_prompt_variants("v1,current", "haiku55")
    assert [c.label for c in cands] == ["haiku55@v1", "haiku55@current"]
    assert [c.prompt_name for c in cands] == ["tutor_system_v1", "tutor_system"]
    with pytest.raises(ValueError):
        parse_prompt_variants("v1,nope", "haiku55")
    with pytest.raises(ValueError):
        parse_prompt_variants("v1", "haiku55")


def _outputs(**extra: object) -> dict:
    reply = {"latency_ms": 100, "cost_eur_micros": 10}
    replies = {"m1": {"text": BAD_REPLY, **reply}, "m2": {"text": GOOD_REPLY, **reply}}
    return {
        "started_at": "2026-12-08T10:00:00+00:00",
        "seed": 1,
        "git_sha": "abc",
        "prompt_version": "123456789abc",
        "scenarios": {
            "mistake": {
                "focus": "f",
                "turns": [{"role": "user", "content": "i is good"}],
                "mapping": {"A": "m1", "B": "m2"},
                "replies": replies,
            },
            "clean": {
                "focus": "f",
                "tip": "never",
                "turns": [{"role": "user", "content": "All good."}],
                "mapping": {"A": "m2", "B": "m1"},
                "replies": replies,
            },
            "interview": {
                "focus": "f",
                "body_correction_ok": True,
                "turns": [{"role": "user", "content": "I have make it."}],
                "mapping": {"A": "m1", "B": "m2"},
                "replies": replies,
            },
        },
        **extra,
    }


def test_aggregate_checks() -> None:
    agg = aggregate(_outputs(), {})
    assert agg["m1"]["tip_unwanted"] == 1 and agg["m2"]["tip_unwanted"] == 0
    assert agg["m1"]["tip_rate"] == 100 and agg["m2"]["tip_rate"] == 0
    assert agg["m1"]["multi_q_rate"] == 100 and agg["m2"]["multi_q_rate"] == 0
    # body_flag_rate skips the exempt interview scenario: 2 counted, both flagged.
    assert agg["m1"]["body_flag_rate"] == 100 and agg["m2"]["body_flag_rate"] == 0
    assert agg["m2"]["mean_tip_why_words"] is None


def test_render_report_old_and_new_formats() -> None:
    old = render_report(_outputs(), {})
    assert old.startswith("# Tutor bake-off") and "Automatic checks" in old
    new = render_report(
        _outputs(kind="prompt_ab", prompt_versions={"m1": "aaa", "m2": "bbb"}), {}, "20261208-1"
    )
    assert new.startswith("# Tutor prompt A/B") and "`m1` = `aaa`" in new
    assert "`20261208-1`" in new


def test_report_path_never_overwrites_another_run(tmp_path: Path) -> None:
    out = _outputs(kind="prompt_ab")
    first = report_path(out, "run1", tmp_path)
    assert first.name == "2026-12-08-tutor-prompt_ab.md"
    first.write_text(render_report(out, {}, "run1"))
    assert report_path(out, "run1", tmp_path) == first  # same run: rewrite its own report
    assert report_path(out, "run2", tmp_path).name == "run2-tutor-prompt_ab.md"


def test_scenarios_flags() -> None:
    scenarios = load_scenarios()
    ids = [s.id for s in scenarios]
    assert len(ids) == len(set(ids)) and len(ids) >= 9
    never = {s.id for s in scenarios if s.tip == "never"}
    assert never == {"tiny_slip", "no_mistake", "memory_due_followup", "memory_not_forced"}
    with_memory = [s for s in scenarios if s.memory]
    assert len(with_memory) == 3
    assert all("What you remember about them" in (s.memory or "") for s in with_memory)
    assert all(s.tip in ("optional", "never") for s in scenarios)


async def test_cmd_run_prompt_ab(ctx, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(bakeoff, "RUNS_DIR", tmp_path)
    run_dir = await bakeoff.cmd_run(ctx, True, 3, prompts="v1,current")
    assert run_dir is not None
    out = json.loads((run_dir / "outputs.json").read_text())
    assert out["kind"] == "prompt_ab"
    assert set(out["prompt_versions"]) == {"good@v1", "good@current"}
    assert len(set(out["prompt_versions"].values())) == 2
    first = next(iter(out["scenarios"].values()))
    assert set(first["replies"]) == {"good@v1", "good@current"}
