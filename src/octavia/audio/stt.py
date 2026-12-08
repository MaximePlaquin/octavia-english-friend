"""Speech-to-text with faster-whisper (CTranslate2), on the CPU, fully local."""

import asyncio
import time
from typing import Any

import structlog

from octavia.audio.codec import WHISPER_RATE, decode_to_pcm
from octavia.audio.text import choose_language
from octavia.audio.types import Transcript, VoiceUnavailable
from octavia.config import Settings

log = structlog.get_logger()

# Segments Whisper itself flags as probably not speech (silence, breath, noise): dropped.
NO_SPEECH_PROB = 0.6
LOW_LOGPROB = -1.0


class WhisperSTT:
    def __init__(self, settings: Settings) -> None:
        self._s = settings
        self._model: Any = None
        self._lock = asyncio.Lock()  # two callers must not load the 480 MB model twice

    async def _get_model(self) -> Any:
        async with self._lock:
            if self._model is None:
                self._model = await asyncio.to_thread(self._load)
        return self._model

    def _load(self) -> Any:
        from faster_whisper import WhisperModel  # heavy import: only when voice is used

        path = self._s.whisper_dir
        if not (path / "model.bin").exists():
            raise VoiceUnavailable(f"Whisper model missing in {path} (run octavia-voice setup)")
        t0 = time.perf_counter()
        model = WhisperModel(
            str(path),
            device="cpu",
            compute_type=self._s.stt_compute_type,
            cpu_threads=self._s.stt_cpu_threads,
            local_files_only=True,
        )
        log.info("stt.loaded", model=self._s.stt_model, ms=int((time.perf_counter() - t0) * 1000))
        return model

    async def warm_up(self) -> None:
        await self._get_model()

    async def transcribe(self, audio: bytes) -> Transcript:
        model = await self._get_model()
        return await asyncio.to_thread(self._transcribe, model, audio)

    def _transcribe(self, model: Any, audio: bytes) -> Transcript:
        t0 = time.perf_counter()
        pcm = decode_to_pcm(audio)
        duration = len(pcm) / WHISPER_RATE
        if duration < 0.3:
            return Transcript("", "en", 0.0, duration)
        _, _, all_probs = model.detect_language(pcm, vad_filter=True)
        probs = dict(all_probs)
        language = choose_language(probs, self._s.stt_french_min_prob)
        segments, _ = model.transcribe(
            pcm,
            language=language,
            beam_size=self._s.stt_beam_size,
            vad_filter=True,
            condition_on_previous_text=False,  # avoids Whisper's repetition loops
        )
        kept = [
            seg.text.strip()
            for seg in segments
            if not (seg.no_speech_prob > NO_SPEECH_PROB and seg.avg_logprob < LOW_LOGPROB)
        ]
        text = " ".join(t for t in kept if t).strip()
        log.info(
            "stt.done",
            audio_s=round(duration, 1),
            language=language,
            p_en=round(probs.get("en", 0.0), 2),
            p_fr=round(probs.get("fr", 0.0), 2),
            chars=len(text),
            ms=int((time.perf_counter() - t0) * 1000),
        )
        log.debug("stt.text", text=text)  # content only at DEBUG (privacy)
        return Transcript(text, language, probs.get(language, 0.0), duration)
