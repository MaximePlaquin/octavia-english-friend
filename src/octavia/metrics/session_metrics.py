"""Per-session metrics of the learner's messages.

- errors per 100 words: the main progress indicator (lower is better);
- MATTR (moving-average type-token ratio): lexical diversity that does NOT depend on text length,
  unlike the plain type-token ratio (long texts always repeat "the", "I"...);
- French share: how much of the session was in French (rising = the level is too hard).
"""

from dataclasses import dataclass

from octavia.metrics.text import words

MATTR_WINDOW = 50
MATTR_MIN_TOKENS = 10

# Tiny stopword lists for a language guess. Ambiguous tokens ("a", "on", "me", "or", "car"...)
# are deliberately absent. Tokens with French diacritics also count as French.
FR_WORDS = frozenset(
    [
        "je",
        "tu",
        "il",
        "elle",
        "nous",
        "vous",
        "ils",
        "elles",
        "le",
        "la",
        "les",
        "des",
        "du",
        "une",
        "un",
        "et",
        "est",
        "pas",
        "que",
        "qui",
        "pour",
        "avec",
        "dans",
        "mais",
        "donc",
        "très",
        "ça",
        "c'est",
        "j'ai",
        "merci",
        "oui",
        "non",
        "pourquoi",
        "comment",
        "quoi",
        "suis",
        "es",
        "sont",
        "ai",
        "as",
        "avons",
        "mon",
        "ma",
        "mes",
        "ton",
        "ta",
        "tes",
        "son",
        "sa",
        "ses",
        "ce",
        "cette",
        "ces",
        "au",
        "aux",
        "ne",
        "plus",
        "moi",
        "toi",
        "lui",
        "leur",
        "y",
        "en",
        "se",
        "veut",
        "dire",
        "comprends",
        "parce",
        "bien",
        "aussi",
        "alors",
    ]
)
EN_WORDS = frozenset(
    [
        "the",
        "is",
        "are",
        "i",
        "you",
        "to",
        "of",
        "and",
        "it",
        "that",
        "have",
        "was",
        "with",
        "for",
        "my",
        "do",
        "not",
        "what",
        "this",
        "he",
        "she",
        "we",
        "they",
        "be",
        "been",
        "were",
        "will",
        "would",
        "can",
        "could",
        "your",
        "his",
        "her",
        "our",
        "their",
        "just",
        "so",
        "but",
        "at",
        "from",
        "about",
        "there",
        "i'm",
        "it's",
        "don't",
        "how",
        "why",
        "yes",
    ]
)
FR_DIACRITICS = set("éèêàçùûôîïœë")


@dataclass(frozen=True)
class SessionMetrics:
    user_messages: int
    user_words: int
    error_count: int | None
    errors_per_100_words: float | None
    mattr: float | None
    mattr_window: int | None
    french_share: float
    expressions_introduced: int
    expressions_reused: int


def mattr(tokens: list[str], window: int = MATTR_WINDOW) -> tuple[float | None, int | None]:
    """(MATTR, window used). Below 10 tokens: (None, None). n <= window: plain TTR."""
    n = len(tokens)
    if n < MATTR_MIN_TOKENS:
        return None, None
    w = min(window, n)
    ratios = [len(set(tokens[i : i + w])) / w for i in range(n - w + 1)]
    return sum(ratios) / len(ratios), w


def is_french(text: str) -> bool:
    toks = words(text)
    fr = sum(1 for t in toks if t in FR_WORDS or any(c in FR_DIACRITICS for c in t))
    en = sum(1 for t in toks if t in EN_WORDS)
    return fr >= 2 and fr > en


def french_share(texts: list[str]) -> float:
    total = sum(len(words(t)) for t in texts)
    if total == 0:
        return 0.0
    return sum(len(words(t)) for t in texts if is_french(t)) / total


def compute(
    user_texts: list[str], error_count: int | None, *, introduced: int = 0, reused: int = 0
) -> SessionMetrics:
    tokens = [w for t in user_texts for w in words(t)]
    m, window = mattr(tokens)
    per100 = (
        round(100 * error_count / len(tokens), 2) if error_count is not None and tokens else None
    )
    return SessionMetrics(
        user_messages=len(user_texts),
        user_words=len(tokens),
        error_count=error_count,
        errors_per_100_words=per100,
        mattr=round(m, 4) if m is not None else None,
        mattr_window=window,
        french_share=round(french_share(user_texts), 4),
        expressions_introduced=introduced,
        expressions_reused=reused,
    )
