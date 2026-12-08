"""Text-to-speech with Kokoro (82M parameters, ONNX), on the CPU, fully local."""

import asyncio
import time
from typing import Any

import structlog

from octavia.audio.codec import encode_ogg_opus
from octavia.audio.types import Speech, VoiceUnavailable
from octavia.config import Settings

log = structlog.get_logger()


class KokoroTTS:
    def __init__(self, settings: Settings) -> None:
        self._s = settings
        self._model: Any = None
        self._lock = asyncio.Lock()

    async def _get_model(self) -> Any:
        async with self._lock:
            if self._model is None:
                self._model = await asyncio.to_thread(self._load)
        return self._model

    def _load(self) -> Any:
        from kokoro_onnx import Kokoro  # heavy import: only when voice is used

        model, voices = self._s.kokoro_model_path, self._s.kokoro_voices_path
        if not (model.exists() and voices.exists()):
            raise VoiceUnavailable(f"Kokoro files missing in {model.parent} (octavia-voice setup)")
        t0 = time.perf_counter()
        kokoro = Kokoro(str(model), str(voices))
        log.info("tts.loaded", ms=int((time.perf_counter() - t0) * 1000))
        return kokoro

    async def warm_up(self) -> None:
        await self._get_model()

    async def synthesize(self, text: str, *, speed: float | None = None) -> Speech:
        model = await self._get_model()
        return await asyncio.to_thread(self._synthesize, model, text, speed or self._s.tts_speed)

    async def synthesize_phonemes(self, ipa: str, *, speed: float | None = None) -> Speech:
        """Speak raw IPA (used by `octavia-voice check` to fake a French accent)."""
        model = await self._get_model()
        speed = speed or self._s.tts_speed
        return await asyncio.to_thread(self._synthesize, model, ipa, speed, True)

    def _synthesize(self, model: Any, text: str, speed: float, is_phonemes: bool = False) -> Speech:
        t0 = time.perf_counter()
        samples, rate = model.create(
            text, voice=self._s.tts_voice, speed=speed, lang="en-us", is_phonemes=is_phonemes
        )
        ogg = encode_ogg_opus(samples, rate)
        duration = len(samples) / rate
        log.info(
            "tts.done",
            chars=len(text),
            audio_s=round(duration, 1),
            kb=len(ogg) // 1024,
            ms=int((time.perf_counter() - t0) * 1000),
        )
        return Speech(ogg, duration)
