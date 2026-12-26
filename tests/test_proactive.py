from datetime import UTC, date, datetime, time, timedelta
from typing import get_args

import pytest

from octavia.agents.analyst import Category
from octavia.core.proactive import (
    CATEGORY_HINTS,
    NudgeBrief,
    ProactiveConfig,
    SentRecord,
    WeekStats,
    due_job,
    parse_time,
    render_brief,
    render_weekly,
    select_brief,
    template_text,
    validate_nudge,
)
from tests.conftest import make_settings

S = make_settings()
CFG = ProactiveConfig.build(S, {})


def paris(y: int, m: int, d: int, hh: int, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=S.tz).astimezone(UTC)


# Thursday 2026-12-10
@pytest.mark.parametrize(
    ("hh", "mm", "due"), [(18, 59, False), (19, 0, True), (21, 59, True), (22, 0, False)]
)
def test_window(hh: int, mm: int, due: bool) -> None:
    assert (due_job(paris(2026, 12, 10, hh, mm), None, [], CFG).job is not None) is due


@pytest.mark.parametrize("day", [date(2026, 3, 29), date(2026, 10, 25)])  # DST changes
def test_dst_days_use_local_time(day: date) -> None:
    at = paris(day.year, day.month, day.day, 19, 1)
    decision = due_job(at, None, [], CFG)
    assert decision.job is not None or day.weekday() == 6  # Sundays are weekly reviews
    assert due_job(at - timedelta(minutes=2), None, [], CFG).job is None


def test_quiet_rules() -> None:
    now = paris(2026, 12, 10, 19, 30)
    assert due_job(now, now - timedelta(minutes=5), [], CFG).reason == "mid-conversation"
    assert due_job(now, paris(2026, 12, 10, 9), [], CFG).reason == "practiced today"
    assert due_job(now, paris(2026, 12, 9, 23), [], CFG).job is not None
    for status in ("pending", "failed", "abandoned", "sent"):
        rec = [SentRecord(date(2026, 12, 10), "daily", status)]
        assert due_job(now, None, rec, CFG).reason == "already handled today"
    muted = ProactiveConfig.build(S, {"nudge_enabled": "0"})
    assert due_job(now, None, [], muted).reason == "muted"


def test_weekly_on_sunday_even_if_practiced() -> None:
    sunday = paris(2026, 12, 13, 19, 10)
    d = due_job(sunday, paris(2026, 12, 13, 9), [], CFG)
    assert d.job is not None and d.job.kind == "weekly" and d.job.dedupe_key == "weekly:2026-12-13"


def test_backoff_after_three_unanswered() -> None:
    now = paris(2026, 12, 10, 19, 30)
    sent = [
        SentRecord(date(2026, 12, d), "daily", "sent", paris(2026, 12, d, 19)) for d in (7, 8, 9)
    ]
    assert due_job(now, paris(2026, 12, 1, 10), sent, CFG).reason.startswith("backing off")
    assert due_job(now, paris(2026, 12, 9, 20), sent, CFG).job is not None  # they replied
    later = paris(2026, 12, 12, 19, 30)  # 3 days after the last one: try again
    assert due_job(later, paris(2026, 12, 1, 10), sent, CFG).job is not None


def test_pref_time_override_and_parse() -> None:
    cfg = ProactiveConfig.build(S, {"nudge_time": "08:30"})
    assert cfg.nudge_time == time(8, 30)
    assert ProactiveConfig.build(S, {"nudge_time": "03:00"}).nudge_time == time(19, 0)
    assert parse_time("18h45") == time(18, 45) and parse_time("25:00") is None


def test_settings_reject_night_times() -> None:
    with pytest.raises(ValueError):
        make_settings(nudge_time="05:00")
    with pytest.raises(ValueError):
        make_settings(nudge_time="22:00", nudge_window_minutes=180)


TODAY = date(2026, 12, 10)
FACT = {"id": 3, "fact": "Has a job interview at a startup", "follow_up_on": "2026-12-09"}


def brief(**kw):
    args = dict(
        facts=[], weaknesses=[], expressions=[], sound_rates={}, recent=[],
        pronounce_available=True,
    )  # fmt: skip
    args.update(kw)
    return select_brief(TODAY, **args)


def test_followup_first_once_and_not_stale() -> None:
    b = brief(facts=[FACT])
    assert b.kind == "followup" and b.target == "fact:3:2026-12-09"
    done = [SentRecord(date(2026, 12, 9), "daily", "failed", target=b.target)]
    assert brief(facts=[FACT], recent=done).kind != "followup"
    old = dict(FACT, follow_up_on="2026-11-20")
    assert brief(facts=[old]).kind != "followup"
    future = dict(FACT, follow_up_on="2026-12-20")
    assert brief(facts=[future]).kind != "followup"


def test_rotation_avoids_yesterdays_kind() -> None:
    weak = [("tense", ("I go", "I went")), ("article", ("I am engineer", "I'm an engineer"))]
    assert brief(weaknesses=weak).kind == "challenge"
    yday = [
        SentRecord(date(2026, 12, 9), "daily", "sent", content_kind="challenge", target="tense")
    ]
    b = brief(weaknesses=weak, sound_rates={"th_voiceless": 0.6}, recent=yday)
    assert b.kind == "pronounce" and b.target == "th_voiceless"
    assert brief(sound_rates={"th_voiceless": 0.6}, pronounce_available=False).kind == "opener"
    expr = [{"expression": "hit the ground running", "status": "practicing"}]
    assert brief(expressions=expr).kind == "expression"


def test_render_brief_and_templates() -> None:
    b = NudgeBrief("pronounce", "th_voiceless", {"sound": "th_voiceless"})
    assert "/pronounce th" in render_brief(b, TODAY) and "Thursday" in render_brief(b, TODAY)
    assert "/pronounce th" in template_text(b, TODAY)
    f = NudgeBrief("followup", "fact:3:x", {"fact": "Has a job interview"})
    assert template_text(f, TODAY).endswith("How did it go?")
    for kind in ("challenge", "expression", "opener"):
        details = {"expression": "hit the ground running"}
        assert template_text(NudgeBrief(kind, None, details), TODAY).count("?") == 1  # type: ignore[arg-type]


def test_validate_nudge() -> None:
    assert validate_nudge('"Hey! How did the interview go?"') == "Hey! How did the interview go?"
    assert validate_nudge("Hey! How are you? What's up?") == "Hey! How are you?"
    assert validate_nudge("Hey 💡 tip. How are you?") is None
    assert validate_nudge("word " * 60 + "?") is None
    assert validate_nudge("I checked my notes. How did it go?") is None
    assert validate_nudge("No question at all.") is None


def test_weekly_render() -> None:
    w = WeekStats(4, 6, 820, (6.0, 4.0), 5, 2, 9, 0.84, "tense")
    text = render_weekly(w)
    assert "4/7 days, 6 chats, 820 words" in text and "6.0 → 4.0 (fewer mistakes 🎉)" in text
    assert "Pronunciation: 9 tries, avg 84 %" in text and text.count("?") == 1


def test_every_error_category_has_its_own_hint() -> None:
    assert set(CATEGORY_HINTS) == set(get_args(Category))
