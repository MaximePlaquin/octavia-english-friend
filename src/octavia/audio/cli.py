"""`uv run octavia-voice setup|check`: download the voice models, then test them end to end.

check: Kokoro says a sentence → OGG/Opus → decoded → Whisper transcribes it back.
No Telegram, no LLM, 0 €.
"""

import argparse
import asyncio
import sys
import time

from pydantic import ValidationError

from octavia.audio.g2p import EspeakG2P
from octavia.audio.models import download_all, missing_models, missing_phoneme_model
from octavia.audio.phonemes import Wav2Vec2Phonemes
from octavia.audio.stt import WhisperSTT
from octavia.audio.tts import KokoroTTS
from octavia.config import Settings
from octavia.logging_setup import setup_logging
from octavia.pronunciation.bank import words_of
from octavia.pronunciation.pipeline import evaluate, expected_for

# (sentence, IPA read by Kokoro with a fake French accent, sound that must be caught)
ACCENTED = [
    ("I think this ship is full.", "aɪ sˈɪŋk sɪs ʃˈɪp ɪz fˈʊl", "th_voiceless"),
    ("I think this ship is full.", "aɪ θˈɪŋk ðɪs ʃˈiːp ɪz fˈʊl", "ih_iy"),
    ("I think this ship is full.", "aɪ θˈɪŋk ðɪs ʃˈɪp ɪz fˈuːl", "uh_uw"),
    ("My brother worked from home.", "maɪ bɹˈʌðɚ wˈɜːkɪd fɹʌm hˈoʊm", "ed_extra"),
    ("He has a huge house.", "hiː hɐz ɐ hjˈuːdʒ ˈaʊs", "h_dropped"),
]
CLEAN = ["I think this ship is full.", "My brother worked from home.", "He has a huge house."]

SAMPLE = "Hey, it's Octavia! I just grabbed a coffee in Brooklyn. How was your day?"


async def _check(settings: Settings) -> int:
    missing = missing_models(settings)
    if missing:
        print("❌ Missing: " + ", ".join(map(str, missing)) + "\n   → uv run octavia-voice setup")
        return 1
    stt, tts = WhisperSTT(settings), KokoroTTS(settings)
    t0 = time.perf_counter()
    await asyncio.gather(stt.warm_up(), tts.warm_up())
    print(f"✅ Models loaded in {time.perf_counter() - t0:.1f} s")
    t0 = time.perf_counter()
    speech = await tts.synthesize(SAMPLE)
    print(
        f"🗣️  TTS: {speech.duration_s:.1f} s of audio, {len(speech.ogg) // 1024} KB, "
        f"in {time.perf_counter() - t0:.1f} s"
    )
    t0 = time.perf_counter()
    tr = await stt.transcribe(speech.ogg)
    took = time.perf_counter() - t0
    print(f"👂 STT ({tr.language}, p={tr.language_probability:.2f}) in {took:.1f} s")
    print(f"   « {tr.text} »")
    ok = "brooklyn" in tr.text.lower()
    print("✅ Voice round trip OK" if ok else "⚠️  Transcript differs from the sample text")
    print()
    pron = await _check_pronunciation(settings, tts) if settings.pronounce_enabled else 0
    return 0 if ok and pron == 0 else 1


async def _check_pronunciation(settings: Settings, tts: KokoroTTS) -> int:
    if missing_phoneme_model(settings):
        print("⚠️  Phoneme model missing: /pronounce disabled (uv run octavia-voice setup)")
        return 1
    rec, g2p = Wav2Vec2Phonemes(settings), EspeakG2P()
    await rec.warm_up()
    failures = 0
    for text in CLEAN:
        exp = expected_for(text, await g2p.phonemize_words(words_of(text)), {})
        a = evaluate(exp, await rec.recognize((await tts.synthesize(text)).ogg))
        ok = a.passed and not a.issues
        failures += not ok
        print(f"{'✅' if ok else '❌'} clean  {round(a.score * 100):3d} %  {text}")
        if not ok:
            print(f"     exp:   {a.expected_str}\n     heard: {a.heard_str}")
    for text, ipa, sound in ACCENTED:
        exp = expected_for(text, await g2p.phonemize_words(words_of(text)), {})
        r = await rec.recognize((await tts.synthesize_phonemes(ipa)).ogg)
        a = evaluate(exp, r, max_issues=3)
        found = [i.confusion.key for i in a.issues]
        ok = sound in found
        failures += not ok
        print(f"{'✅' if ok else '❌'} accent {sound:13s} → reported {found}")
        if not ok:
            print(f"     exp:   {a.expected_str}\n     heard: {a.heard_str}")
    print("✅ Pronunciation self-test OK" if not failures else f"❌ {failures} check(s) failed")
    return 1 if failures else 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="octavia-voice")
    parser.add_argument("command", choices=["setup", "check"])
    args = parser.parse_args()
    try:
        settings = Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        print(f"❌ Invalid configuration: {exc}", file=sys.stderr)
        sys.exit(1)
    setup_logging("WARNING", "console")
    if args.command == "setup":
        download_all(settings)
        print("✅ Voice models ready" if not missing_models(settings) else "❌ Still missing files")
        sys.exit(0 if not missing_models(settings) else 1)
    sys.exit(asyncio.run(_check(settings)))
