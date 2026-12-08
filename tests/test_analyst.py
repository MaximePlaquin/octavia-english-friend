"""Analyst request building and output validation (pure, no network)."""

import json
from datetime import date

import pytest

from octavia.agents.analyst import (
    AnalystOutputError,
    KnownFact,
    SourceMessage,
    TrackedExpression,
    build_analyst_request,
    build_repair_request,
    normalize,
    parse_output,
)
from octavia.prompts.loader import load_prompt

DAY = date(2026, 12, 8)
MSGS = [
    SourceMessage(1, "user", "Hey! Yesterday I have go to a meetup about AI agents.", "t1"),
    SourceMessage(2, "assistant", "Nice! I went to one last week, it was a blast.", "t2"),
    SourceMessage(3, "user", "I am agree, it depends of the team. I’m gonna hit the road.", "t3"),
    SourceMessage(4, "assistant", "Totally. Let's touch base next week?", "t4"),
]


def _build(budget: int = 8000):
    return build_analyst_request(
        MSGS,
        [KnownFact(3, "Works as a backend developer.")],
        [TrackedExpression(7, "hit the road")],
        DAY,
        max_tokens=3000,
        transcript_budget_tokens=budget,
        timeout_s=90,
    )


def _parse(payload: dict | str):
    _, index, _ = _build()
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return parse_output(
        text, index, known_fact_ids={3}, tracked_expression_ids={7}, session_date=DAY
    )


def _err(**kw):
    base = {
        "msg": "L1",
        "category": "tense",
        "original": "Yesterday I have go",
        "corrected": "Yesterday I went",
        "explanation_fr": "Passé daté → went.",
    }
    return {**base, **kw}


# --- request ------------------------------------------------------------------
def test_request_shape() -> None:
    req, index, truncated = _build()
    assert req.system_stable == load_prompt("analyst_system").text
    assert "2026" not in req.system_stable  # no date in the cacheable prefix
    assert req.messages[-1].role == "user" and req.timeout_s == 90 and not truncated
    text = req.messages[0].content
    assert "[L1] LEARNER:" in text and "[O2] OCTAVIA:" in text and "[3] Works as" in text
    assert "[7] hit the road" in text and "2026-12-08 (Tuesday)" in text
    assert set(index.by_ref) == {"L1", "L2", "O1", "O2"}


def test_truncation_keeps_newest_with_stable_refs() -> None:
    req, index, truncated = _build(budget=40)
    text = req.messages[0].content
    assert truncated and "earlier messages omitted" in text
    assert "[O2] OCTAVIA:" in text and "[L1] LEARNER:" not in text
    assert set(index.by_ref) == {"L1", "L2", "O1", "O2"}  # all still verifiable


def test_repair_request() -> None:
    req, _, _ = _build()
    rep = build_repair_request(req, "not json", "invalid JSON")
    assert [m.role for m in rep.messages] == ["user", "assistant", "user"]
    assert "invalid JSON" in rep.messages[-1].content


# --- parsing --------------------------------------------------------------------
def test_valid_output_and_fences() -> None:
    payload = {
        "errors": [
            _err(),
            _err(msg="L2", category="calque", original="I am agree", corrected="I agree"),
        ],
        "expressions_introduced": [
            {
                "msg": "O2",
                "expression": "Touch base",
                "excerpt": "touch base next week",
                "meaning_fr": "reprendre contact",
            }
        ],
        "expressions_reused": [{"id": 7, "msg": "L2", "excerpt": "gonna hit the road"}],
        "facts": [
            {"op": "new", "id": None, "fact": "Went to an AI meetup.", "follow_up_on": "2026-12-10"}
        ],
    }
    r = _parse("```json\n" + json.dumps(payload) + "\n```")
    assert [e.message_id for e in r.errors] == [1, 3] and r.errors[0].occurred_at == "t1"
    assert r.introduced[0].norm == "touch base" and r.introduced[0].message_id == 4
    assert r.reused[0].expression_id == 7 and r.facts[0].follow_up_on == "2026-12-10"
    assert r.dropped == {} and r.kept == 5


@pytest.mark.parametrize("text", ["garbage", "[1, 2]", '{"errors": "nope"}'])
def test_unusable_output_raises(text: str) -> None:
    with pytest.raises(AnalystOutputError):
        _parse(text)


def test_missing_keys_mean_empty() -> None:
    assert _parse({}).kept == 0


def test_bad_items_are_dropped_not_fatal() -> None:
    r = _parse(
        {
            "errors": [
                _err(category="spelling"),  # outside the taxonomy
                _err(original="I have gone to the moon"),  # hallucinated excerpt
                _err(msg="L1", original="I went to one last week", corrected="x"),  # Octavia's
                _err(corrected="yesterday I HAVE go"),  # unchanged after normalisation
                _err(),
            ],
            "expressions_introduced": [
                {
                    "msg": "O1",
                    "expression": "hit the road",
                    "excerpt": "gonna hit the road",
                    "meaning_fr": "partir",
                }  # learner line, not Octavia's
            ],
            "expressions_reused": [{"id": 99, "msg": "L2", "excerpt": "hit the road"}],
            "facts": [
                {"op": "update", "id": 42, "fact": "Unknown fact id."},
                {"op": "retire", "id": None},
                {"op": "new", "id": None, "fact": "Likes AI.", "follow_up_on": "2030-01-01"},
            ],
        }
    )
    assert len(r.errors) == 1 and r.introduced == [] and r.reused == []
    assert len(r.facts) == 1 and r.facts[0].follow_up_on is None  # far date → null, fact kept
    assert r.dropped == {
        "error_schema": 1,
        "error_excerpt_not_found": 2,
        "error_unchanged": 1,
        "expression_excerpt_not_found": 1,
        "reuse_unknown_id": 1,
        "fact_unknown_id": 1,
        "fact_schema": 1,
    }


def test_excerpt_normalisation_and_fallback_ref() -> None:
    # curly apostrophe in the source, straight in the excerpt, wrong msg ref, other case
    r = _parse(
        {
            "errors": [
                _err(
                    msg="L1",
                    category="naturalness",
                    original="I'M GONNA hit",
                    corrected="I'm going to hit",
                )
            ]
        }
    )
    assert len(r.errors) == 1 and r.errors[0].message_id == 3
    assert normalize("  “Hello,”  World! ") == 'hello," world'


def test_duplicates_and_caps() -> None:
    r = _parse({"errors": [_err()] * 5 + [_err()] * 30})
    assert len(r.errors) == 3
    assert r.dropped["over_cap"] == 10 and r.dropped["error_duplicate"] == 22
