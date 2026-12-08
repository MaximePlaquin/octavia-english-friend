import numpy as np
import pytest

from octavia.audio.codec import decode_to_pcm, encode_ogg_opus
from octavia.audio.text import choose_language, clean_for_speech


def test_clean_drops_tip_emojis_urls_markdown() -> None:
    text = (
        "Stop, I need pictures 😍 right now! See https://x.com/cat **so** cute.\n\n"
        '💡 A native would say: "I\'m 30." You "are" an age.'
    )
    out = clean_for_speech(text)
    assert "💡" not in out and "native" not in out
    assert "😍" not in out and "http" not in out and "*" not in out
    assert out.startswith("Stop, I need pictures right now!")


def test_clean_caps_at_a_sentence_end() -> None:
    text = "One short sentence. " * 100
    out = clean_for_speech(text, max_chars=50)
    assert len(out) <= 50 and out.endswith(".")


@pytest.mark.parametrize(
    ("probs", "expected"),
    [
        ({"en": 0.9, "fr": 0.1}, "en"),
        ({"en": 0.3, "fr": 0.7}, "fr"),
        ({"en": 0.45, "fr": 0.55}, "en"),  # hesitation (French accent in English) → English
        ({"de": 0.9}, "en"),
    ],
)
def test_choose_language_biased_to_english(probs: dict[str, float], expected: str) -> None:
    assert choose_language(probs, 0.6) == expected


def test_codec_round_trip() -> None:
    rate = 24_000
    t = np.arange(rate) / rate  # 1 s
    tone = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    ogg = encode_ogg_opus(tone, rate)
    assert ogg[:4] == b"OggS"
    pcm = decode_to_pcm(ogg)  # back to 16 kHz mono float32
    assert pcm.dtype == np.float32
    assert abs(len(pcm) / 16_000 - 1.0) < 0.1
    assert 0.1 < float(np.abs(pcm).max()) <= 1.0
