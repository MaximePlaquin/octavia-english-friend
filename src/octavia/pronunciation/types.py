"""Data shapes of the pronunciation pipeline (all immutable)."""

from dataclasses import dataclass, field
from typing import Literal

SoundKey = str  # a key of data/confusions.toml, e.g. "th_voiceless"


@dataclass(frozen=True)
class ExpPhone:
    """One expected phone: what a native would say (from espeak)."""

    symbol: str  # IPA, stress removed
    cls: str  # canonical class, e.g. "TH" (phones.py)
    word_index: int
    pos: int  # position in its word
    last: bool  # last phone of its word
    stressed: bool


@dataclass(frozen=True)
class HeardPhone:
    """One recognised phone: what the user actually said (from the phoneme model)."""

    symbol: str
    cls: str
    prob: float = 1.0  # model confidence (mean softmax over its frames)
    start_s: float = 0.0
    end_s: float = 0.0


@dataclass(frozen=True)
class Expected:
    text: str
    words: tuple[str, ...]
    phones: tuple[ExpPhone, ...]


@dataclass(frozen=True)
class Recognition:
    phones: tuple[HeardPhone, ...]
    audio_s: float
    ms: int
    model: str


@dataclass(frozen=True)
class AlignOp:
    kind: Literal["match", "sub", "del", "ins"]
    exp: int | None  # index in Expected.phones
    heard: int | None  # index in Recognition.phones
    after: int = -1  # for "ins": index of the expected phone just before (-1 = start)
    edge: bool = False  # "ins" before the first / after the last expected phone (free)


@dataclass(frozen=True)
class Confusion:
    key: SoundKey
    label: str  # "th as in think"
    kind: Literal["sub", "rule"]
    expected: frozenset[str] = frozenset()  # canonical classes (kind "sub")
    wrong: frozenset[str] = frozenset()
    stressed_only: bool = False
    cue_en: str = ""
    tip_fr: str | None = None
    pair: tuple[str, str] | None = None  # (wrong, right), e.g. ("sink", "think")
    ignore_words: frozenset[str] = frozenset()
    priority: int = 5  # lower = reported first


@dataclass(frozen=True)
class SoundCheck:
    """One chance to get a tracked sound right (an "opportunity")."""

    sound: SoundKey
    word: str
    ok: bool
    heard: str | None = None


@dataclass(frozen=True)
class Issue:
    confusion: Confusion
    word: str
    heard: str | None


@dataclass(frozen=True)
class Assessment:
    score: float  # 0..1, share of expected phones said acceptably
    checks: tuple[SoundCheck, ...]
    issues: tuple[Issue, ...]
    passed: bool
    expected_str: str = ""
    heard_str: str = ""


@dataclass(frozen=True)
class Sentence:
    id: str
    text: str
    targets: tuple[SoundKey, ...]
    level: int = 1
    ipa: dict[str, str] = field(default_factory=dict)  # per-word overrides when espeak is wrong
