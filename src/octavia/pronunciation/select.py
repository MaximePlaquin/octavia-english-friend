"""Which sentence next: the user's weakest sound, with some exploration and rotation."""

import random
from collections.abc import Iterable
from datetime import datetime

from octavia.pronunciation.types import Sentence, SoundKey


def sound_miss_rates(
    events: Iterable[tuple[SoundKey, bool, datetime]],
    now: datetime,
    half_life_days: float = 14,
    prior_n: float = 2,
    prior_rate: float = 0.5,
) -> dict[SoundKey, float]:
    """Decayed misses / decayed opportunities, with a prior (unseen sounds start at 0.5)."""
    miss: dict[SoundKey, float] = {}
    total: dict[SoundKey, float] = {}
    for sound, ok, at in events:
        w = 0.5 ** (max(0.0, (now - at).total_seconds() / 86_400) / half_life_days)
        total[sound] = total.get(sound, 0.0) + w
        if not ok:
            miss[sound] = miss.get(sound, 0.0) + w
    return {s: (miss.get(s, 0.0) + prior_n * prior_rate) / (total[s] + prior_n) for s in total}


def pick_sentence(
    bank: tuple[Sentence, ...] | list[Sentence],
    rates: dict[SoundKey, float],
    *,
    rng: random.Random,
    recent_ids: list[str] = (),  # type: ignore[assignment]
    requested: SoundKey | None = None,
    explore: float = 0.25,
    prior_rate: float = 0.5,
) -> Sentence:
    pool = [s for s in bank if s.id not in recent_ids] or list(bank)
    sounds = sorted({t for s in pool for t in s.targets})
    if requested and any(requested in s.targets for s in pool):
        sound = requested
    elif rng.random() < explore:
        sound = rng.choice(sounds)
    else:
        sound = max(sounds, key=lambda s: (rates.get(s, prior_rate), s))
    candidates = [s for s in pool if sound in s.targets]
    return rng.choice(candidates)
