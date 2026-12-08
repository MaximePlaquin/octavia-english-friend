"""IPA symbols → canonical classes, so espeak's notation and the model's can be compared.

espeak and the phoneme model don't always write a sound the same way ("ɜː" vs "ɚ", "ɪɹ" as one
token, "ɐ" vs "ə"…). Both sides go through `expand()`: stress removed, r-coloured combos split,
then each symbol mapped to a class (ARPAbet-like names). `equivalent()` adds tolerance for
variants a native uses too (flap t, reduced vowels…): never reported, never counted as errors.
"""

from octavia.pronunciation.types import Expected, ExpPhone, HeardPhone

STRESS = "ˈˌ"

# Multi-sound tokens (in espeak output or the model vocab) → their parts.
SPLIT: dict[str, tuple[str, ...]] = {
    "ɪɹ": ("ɪ", "ɹ"),
    "ɛɹ": ("ɛ", "ɹ"),
    "ʊɹ": ("ʊ", "ɹ"),
    "ɔːɹ": ("ɔː", "ɹ"),
    "oːɹ": ("oː", "ɹ"),
    "ɑːɹ": ("ɑː", "ɹ"),
    "aɪɚ": ("aɪ", "ɚ"),
    "aɪə": ("aɪ", "ə"),
    "iə": ("iː", "ə"),
    "əl": ("ə", "l"),
    "n̩": ("ə", "n"),
    "l̩": ("ə", "l"),
}

CANON: dict[str, str] = {
    # vowels
    "iː": "IY", "i": "IY_U", "ɪ": "IH", "ᵻ": "IX", "ɨ": "IX",
    "ɛ": "EH", "e": "EH", "eɪ": "EY", "eː": "EY",
    "æ": "AE", "a": "A_FR", "aː": "A_FR",
    "ʌ": "AH", "ə": "AX", "ɐ": "AX",
    "ɚ": "ER", "ɜː": "ER", "ɜ": "ER", "ɝ": "ER",
    "ɑː": "AA", "ɑ": "AA", "ɒ": "AA",
    "ɔː": "AO", "ɔ": "AO", "oː": "OW", "o": "OW", "oʊ": "OW", "əʊ": "OW",
    "ʊ": "UH", "uː": "UW", "u": "UW",
    "aɪ": "AY", "aʊ": "AW", "ɔɪ": "OY",
    "y": "Y_FR", "yː": "Y_FR", "ø": "EU_FR", "øː": "EU_FR", "œ": "EU_FR",
    "ɑ̃": "NASAL", "ɔ̃": "NASAL", "ɛ̃": "NASAL", "œ̃": "NASAL",
    # consonants
    "p": "P", "b": "B", "t": "T", "d": "D", "k": "K", "ɡ": "G", "g": "G",
    "f": "F", "v": "V", "θ": "TH", "ð": "DH", "s": "S", "z": "Z",
    "ʃ": "SH", "ʒ": "ZH", "h": "H", "tʃ": "CH", "dʒ": "JH",
    "m": "M", "n": "N", "ŋ": "NG", "l": "L", "ɫ": "L",
    "ɹ": "R", "ɻ": "R", "r": "R_TRILL", "ʁ": "R_FR", "χ": "R_FR", "x": "R_FR", "ʀ": "R_FR",
    "w": "W", "j": "Y", "ɾ": "FLAP", "ʔ": "Q",
}  # fmt: skip

_VOWELS = "IY IY_U IH IX EH EY AE A_FR AH AX ER AA AO OW UH UW AY AW OY Y_FR EU_FR NASAL"
VOWELS = frozenset(_VOWELS.split())

# Pairs a native would also produce: same sound for our purposes.
_EQUIV = {
    frozenset(p)
    for p in [
        ("FLAP", "T"), ("FLAP", "D"), ("Q", "T"),
        ("IX", "IH"), ("IX", "AX"), ("IY_U", "IY"), ("IY_U", "IH"),
        ("AO", "AA"), ("AO", "OW"), ("ER", "AX"),
    ]
}  # fmt: skip


def strip_stress(symbol: str) -> tuple[str, bool]:
    stressed = any(c in symbol for c in STRESS)
    return symbol.translate({ord(c): None for c in STRESS}), stressed


def expand(symbol: str) -> list[tuple[str, str]]:
    """One IPA token → [(symbol, class)], stress removed and combos split."""
    base, _ = strip_stress(symbol)
    parts = SPLIT.get(base, (base,))
    return [(p, CANON.get(p, f"?{p}")) for p in parts]


def is_vowel(cls: str) -> bool:
    return cls in VOWELS


def equivalent(a: str, b: str) -> bool:
    if a == b:
        return True
    if "AX" in (a, b):  # schwa: unstressed, any vowel quality is fine
        return is_vowel(a) and is_vowel(b)
    return frozenset((a, b)) in _EQUIV


def build_expected(text: str, words: list[str], per_word: list[list[str]]) -> Expected:
    """espeak's per-word IPA tokens (stress kept) → Expected, with canonical classes."""
    phones: list[ExpPhone] = []
    for wi, tokens in enumerate(per_word):
        flat: list[tuple[str, str, bool]] = []
        for tok in tokens:
            _, stressed = strip_stress(tok)
            flat.extend((sym, cls, stressed) for sym, cls in expand(tok))
        for pos, (sym, cls, stressed) in enumerate(flat):
            phones.append(ExpPhone(sym, cls, wi, pos, pos == len(flat) - 1, stressed))
    return Expected(text, tuple(words), tuple(phones))


def heard_from_tokens(tokens: list[tuple[str, float, float, float]]) -> tuple[HeardPhone, ...]:
    """Model tokens (symbol, prob, start_s, end_s) → HeardPhones (combos split, same timing)."""
    return tuple(
        HeardPhone(sym, cls, prob, start, end)
        for tok, prob, start, end in tokens
        for sym, cls in expand(tok)
    )
