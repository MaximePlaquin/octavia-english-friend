"""Pure text helpers around speech (no models: unit-testable)."""

import re

_EMOJI = re.compile("[\U0001f000-\U0001faff\U00002600-\U000027bf\U0001f1e6-\U0001f1ff‍️⭐⭕]+")
_URL = re.compile(r"https?://\S+")
_MARKDOWN = re.compile(r"[*_`#>~]+")


def clean_for_speech(text: str, max_chars: int = 1200) -> str:
    """What Octavia's voice should actually read out.

    Drops the 💡 tip line (it stays in the text message), emojis, URLs and markdown
    symbols, and caps the length at a sentence boundary (long TTS = long wait).
    """
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("💡")]
    out = "\n".join(lines)
    out = _URL.sub("", out)
    out = _EMOJI.sub("", out)
    out = _MARKDOWN.sub("", out)
    out = re.sub(r"[ \t]+", " ", out)
    out = re.sub(r"\s*\n\s*", "\n", out).strip()
    out = re.sub(r" ([,.!?…])", r"\1", out)
    if len(out) > max_chars:
        window = out[:max_chars]
        ends = [m.end() for m in re.finditer(r"[.!?…](?:\s|$)", window)]
        out = window[: ends[-1]].strip() if ends else window.rsplit(" ", 1)[0]
    return out


def choose_language(probs: dict[str, float], french_min_prob: float = 0.6) -> str:
    """Transcribe in French only when Whisper is clearly sure it's French; else English.

    A French accent in English often makes Whisper hesitate between en and fr. Transcribing
    accented English "as French" would produce a translation-like mess, so the bias is English.
    """
    p_fr, p_en = probs.get("fr", 0.0), probs.get("en", 0.0)
    return "fr" if p_fr >= french_min_prob and p_fr > p_en else "en"
