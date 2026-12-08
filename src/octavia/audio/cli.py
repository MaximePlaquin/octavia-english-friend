"""`uv run octavia-voice setup|check`: download the voice models, then test them end to end.

check: Kokoro says a sentence → OGG/Opus → decoded → Whisper transcribes it back.
No Telegram, no LLM, 0 €.
"""

import argparse
import asyncio
import sys
import time

from pydantic import ValidationError

from octavia.audio.models import download_all, missing_models
from octavia.audio.stt import WhisperSTT
from octavia.audio.tts import KokoroTTS
from octavia.config import Settings
from octavia.logging_setup import setup_logging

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
    return 0 if ok else 1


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
