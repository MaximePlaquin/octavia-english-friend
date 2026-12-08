"""The drill sentence bank (data/sentences.toml)."""

import re
import tomllib
from functools import cache
from importlib import resources

from octavia.pronunciation.types import Sentence

_WORD = re.compile(r"[A-Za-z']+")


def words_of(text: str) -> list[str]:
    return _WORD.findall(text)


@cache
def load_bank() -> tuple[Sentence, ...]:
    raw = tomllib.loads(
        resources.files("octavia.pronunciation").joinpath("data/sentences.toml").read_text()
    )
    return tuple(
        Sentence(
            id=s["id"],
            text=s["text"],
            targets=tuple(s["targets"]),
            level=int(s.get("level", 1)),
            ipa=dict(s.get("ipa", {})),
        )
        for s in raw["sentence"]
    )


def by_id(sentence_id: str) -> Sentence | None:
    return next((s for s in load_bank() if s.id == sentence_id), None)
