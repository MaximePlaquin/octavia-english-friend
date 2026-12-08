"""Loads the confusion table (data/confusions.toml) and the /pronounce aliases."""

import tomllib
from functools import cache
from importlib import resources

from octavia.pronunciation.types import Confusion, SoundKey

# What the user can type after /pronounce.
ALIASES: dict[str, SoundKey] = {
    "th": "th_voiceless",
    "think": "th_voiceless",
    "this": "th_voiced",
    "th-voiced": "th_voiced",
    "ship": "ih_iy",
    "sheep": "iy_ih",
    "full": "uh_uw",
    "r": "r_french",
    "cat": "ae",
    "cup": "ah",
    "h": "h_dropped",
    "ed": "ed_extra",
    "ng": "ng",
    "final": "final_cons",
}


@cache
def load_confusions() -> dict[SoundKey, Confusion]:
    raw = tomllib.loads(
        resources.files("octavia.pronunciation").joinpath("data/confusions.toml").read_text()
    )
    out: dict[SoundKey, Confusion] = {}
    for c in raw["confusion"]:
        out[c["key"]] = Confusion(
            key=c["key"],
            label=c["label"],
            kind=c["kind"],
            expected=frozenset(c.get("expected", [])),
            wrong=frozenset(c.get("wrong", [])),
            stressed_only=bool(c.get("stressed_only", False)),
            cue_en=c.get("cue_en", ""),
            tip_fr=c.get("tip_fr"),
            pair=tuple(c["pair"]) if c.get("pair") else None,  # type: ignore[arg-type]
            ignore_words=frozenset(c.get("ignore_words", [])),
            priority=int(c.get("priority", 5)),
        )
    return out


def confusable_pairs(confusions: dict[SoundKey, Confusion]) -> frozenset[frozenset[str]]:
    """(expected, wrong) class pairs: cheap substitutions for the aligner."""
    return frozenset(
        frozenset((e, w)) for c in confusions.values() for e in c.expected for w in c.wrong
    ) | frozenset({frozenset(("NG", "N"))})


def resolve_alias(arg: str) -> SoundKey | None:
    arg = arg.strip().lower()
    if arg in load_confusions():
        return arg
    return ALIASES.get(arg)
