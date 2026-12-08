"""Phoneme recognition with wav2vec2 (espeak IPA, CTC), ONNX int8 on the CPU, fully local.

Unlike Whisper (which outputs the most likely WORDS, hiding accent errors), this model
outputs the SOUNDS it heard: "aɪ s ɪ ŋ k" when you say "I think" with an s.
"""

import asyncio
import json
import time
from typing import Any

import numpy as np
import structlog

from octavia.audio.codec import WHISPER_RATE, decode_to_pcm
from octavia.audio.ctc import ctc_greedy
from octavia.audio.types import VoiceUnavailable
from octavia.config import Settings
from octavia.pronunciation.phones import heard_from_tokens
from octavia.pronunciation.types import Recognition

log = structlog.get_logger()


class Wav2Vec2Phonemes:
    def __init__(self, settings: Settings) -> None:
        self._s = settings
        self._loaded: tuple[Any, dict[int, str], int, str] | None = None
        self._lock = asyncio.Lock()

    async def _get(self) -> tuple[Any, dict[int, str], int, str]:
        async with self._lock:
            if self._loaded is None:
                self._loaded = await asyncio.to_thread(self._load)
        return self._loaded

    def _load(self) -> tuple[Any, dict[int, str], int, str]:
        import onnxruntime as ort

        path = self._s.phoneme_model_path
        vocab_path = self._s.phoneme_dir / "vocab.json"
        if not (path.exists() and vocab_path.exists()):
            raise VoiceUnavailable(f"Phoneme model missing in {path.parent} (octavia-voice setup)")
        t0 = time.perf_counter()
        opts = ort.SessionOptions()
        if self._s.phoneme_cpu_threads:
            opts.intra_op_num_threads = self._s.phoneme_cpu_threads
        session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        vocab: dict[str, int] = json.loads(vocab_path.read_text())
        id2tok = {i: t for t, i in vocab.items()}
        input_name = session.get_inputs()[0].name  # never hard-code: read it from the model
        log.info(
            "phonemes.loaded",
            variant=self._s.phoneme_model_variant,
            input=input_name,
            ms=int((time.perf_counter() - t0) * 1000),
        )
        return session, id2tok, vocab.get("<pad>", 0), input_name

    async def warm_up(self) -> None:
        await self._get()

    async def recognize(self, audio: bytes) -> Recognition:
        loaded = await self._get()
        return await asyncio.to_thread(self._recognize, loaded, audio)

    def _recognize(self, loaded: tuple[Any, dict[int, str], int, str], audio: bytes) -> Recognition:
        session, id2tok, pad_id, input_name = loaded
        t0 = time.perf_counter()
        pcm = decode_to_pcm(audio)[: self._s.pronounce_max_attempt_seconds * WHISPER_RATE]
        audio_s = len(pcm) / WHISPER_RATE
        if audio_s < 0.3:
            return Recognition((), audio_s, 0, self._s.phoneme_model_variant)
        x = (pcm - pcm.mean()) / np.sqrt(pcm.var() + 1e-7)  # the model's expected normalisation
        logits = session.run(None, {input_name: x[None, :].astype(np.float32)})[0][0]
        tokens = ctc_greedy(logits, id2tok, pad_id, audio_s / max(1, logits.shape[0]))
        phones = heard_from_tokens(tokens)
        ms = int((time.perf_counter() - t0) * 1000)
        log.info("phonemes.done", audio_s=round(audio_s, 1), n_phones=len(phones), ms=ms)
        log.debug("phonemes.heard", phones=" ".join(p.symbol for p in phones))
        return Recognition(phones, audio_s, ms, f"wav2vec2-espeak-{self._s.phoneme_model_variant}")
