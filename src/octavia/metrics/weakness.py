"""Weakness score per error category, with exponential decay (computed at read time, ADR-017).

score(category) = Σ over its errors of 0.5 ** (age_in_days / half_life_days)
An error from today weighs 1, one from `half_life_days` ago weighs 0.5, and so on: old mistakes
fade away unless they come back. Nothing is stored, so the half-life can change at any time.
"""

from collections.abc import Iterable
from datetime import datetime


def decayed_scores(
    events: Iterable[tuple[str, datetime]], now: datetime, half_life_days: float
) -> dict[str, float]:
    scores: dict[str, float] = {}
    for category, at in events:
        age_days = max(0.0, (now - at).total_seconds() / 86400)
        scores[category] = scores.get(category, 0.0) + 0.5 ** (age_days / half_life_days)
    return scores
