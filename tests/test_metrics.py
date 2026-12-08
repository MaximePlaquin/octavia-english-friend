from datetime import UTC, datetime, timedelta

import pytest

from octavia.metrics.session_metrics import compute, french_share, is_french, mattr
from octavia.metrics.text import words
from octavia.metrics.weakness import decayed_scores


def test_words() -> None:
    assert words("I'm GOOD, très bien! It’s ok") == ["i'm", "good", "très", "bien", "it's", "ok"]


def test_mattr_hand_computed() -> None:
    toks = list("aabacabbcc") + ["d", "e"]  # 12 tokens
    value, w = mattr(toks, window=3)
    windows = [toks[i : i + 3] for i in range(10)]
    assert w == 3 and value == pytest.approx(sum(len(set(x)) / 3 for x in windows) / 10)


def test_mattr_falls_back_to_ttr_and_none() -> None:
    toks = ["a", "b", "a", "c", "d", "e", "f", "g", "h", "i"]
    assert mattr(toks, window=50) == (0.9, 10)
    assert mattr(["a"] * 9) == (None, None)


def test_french_share() -> None:
    assert french_share(["I went to a meetup yesterday"]) == 0
    assert french_share(["je comprends pas ce que ça veut dire"]) == 1
    mixed = ["I like it a lot", "je comprends pas"]  # 5 EN words, 3 FR words
    assert french_share(mixed) == pytest.approx(3 / 8)
    assert not is_french("on a car")  # ambiguous words are ignored


def test_compute_errors_per_100_words() -> None:
    m = compute(["one two three four five"] * 4, 2)
    assert m.user_words == 20 and m.errors_per_100_words == 10.0 and m.user_messages == 4
    assert compute([], 0).errors_per_100_words is None
    assert compute(["hello there"], None).errors_per_100_words is None


def test_decay() -> None:
    now = datetime(2026, 12, 8, tzinfo=UTC)
    events = [
        ("tense", now),
        ("tense", now - timedelta(days=14)),
        ("article", now + timedelta(days=1)),  # future: clamped to age 0
    ]
    scores = decayed_scores(events, now, half_life_days=14)
    assert scores == {"tense": pytest.approx(1.5), "article": pytest.approx(1.0)}
