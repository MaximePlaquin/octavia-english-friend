"""Grapheme-to-phoneme with espeak-ng (shipped with kokoro-onnx): the "expected" pronunciation.

espeak-ng keeps process-global state, and Kokoro phonemizes through it too: concurrent calls
would corrupt each other. We reuse Kokoro's own lock (a private symbol, hence the kokoro-onnx
pin in pyproject.toml), with a fallback lock of our own.
"""

import asyncio
import logging
import threading
from typing import Any

try:  # pragma: no cover - depends on kokoro-onnx internals
    from kokoro_onnx.tokenizer import _espeak_lock as ESPEAK_LOCK
except ImportError:  # pragma: no cover
    ESPEAK_LOCK = threading.Lock()


class EspeakG2P:
    def __init__(self, language: str = "en-us") -> None:
        self._language = language
        self._backend: Any = None
        self._sep: Any = None
        self._cache: dict[tuple[str, ...], list[list[str]]] = {}

    def _get_backend(self) -> Any:
        if self._backend is None:
            import espeakng_loader
            from phonemizer.backend import EspeakBackend
            from phonemizer.backend.espeak.wrapper import EspeakWrapper
            from phonemizer.separator import Separator

            EspeakWrapper.set_library(espeakng_loader.get_library_path())
            EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
            quiet = logging.getLogger("octavia.espeak")
            quiet.setLevel(logging.ERROR)  # "words count mismatch": handled by our fallback
            self._backend = EspeakBackend(self._language, with_stress=True, logger=quiet)
            self._sep = Separator(phone=" ", word="|", syllable="")
        return self._backend

    def _phonemize(self, texts: list[str]) -> list[str]:
        with ESPEAK_LOCK:
            backend = self._get_backend()
            return backend.phonemize(texts, separator=self._sep, strip=True)

    def phonemize_words_sync(self, words: list[str]) -> list[list[str]]:
        key = tuple(words)
        if key not in self._cache:
            # Whole sentence first (better liaisons); word by word if espeak merged words.
            out = self._phonemize([" ".join(words)])[0].split("|")
            if len(out) != len(words):
                out = self._phonemize(list(words))
            self._cache[key] = [w.split() for w in out]
        return self._cache[key]

    async def phonemize_words(self, words: list[str]) -> list[list[str]]:
        return await asyncio.to_thread(self.phonemize_words_sync, words)
