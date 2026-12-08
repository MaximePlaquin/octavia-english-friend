"""Expected + recognition → assessment (pure glue, shared by the drill and the self-test)."""

from octavia.pronunciation.align import align
from octavia.pronunciation.assess import assess
from octavia.pronunciation.bank import words_of
from octavia.pronunciation.confusions import confusable_pairs, load_confusions
from octavia.pronunciation.phones import build_expected
from octavia.pronunciation.types import Assessment, Expected, Recognition, SoundKey


def expected_for(text: str, per_word: list[list[str]], overrides: dict[str, str]) -> Expected:
    words = words_of(text)
    per_word = [
        overrides[w.lower()].split() if w.lower() in overrides else p
        for w, p in zip(words, per_word, strict=True)
    ]
    return build_expected(text, words, per_word)


def evaluate(
    expected: Expected,
    rec: Recognition,
    *,
    targets: tuple[SoundKey, ...] = (),
    heard_words: set[str] | None = None,
    max_issues: int = 2,
    pass_score: float = 0.8,
    min_confidence: float = 0.5,
) -> Assessment:
    confusions = load_confusions()
    ops = align(
        [p.cls for p in expected.phones],
        [p.cls for p in rec.phones],
        confusable_pairs(confusions),
    )
    return assess(
        expected,
        rec.phones,
        ops,
        confusions,
        targets=targets,
        heard_words=heard_words,
        max_issues=max_issues,
        pass_score=pass_score,
        min_confidence=min_confidence,
    )
