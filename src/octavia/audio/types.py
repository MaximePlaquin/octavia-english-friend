"""Voice ports: what core/ needs from speech engines, without knowing which ones.

Same idea as the LLMProvider port (ADR-009): core/voice.py talks to these protocols,
audio/stt.py and audio/tts.py implement them, tests use audio/fake.py.
"""

from dataclasses import dataclass
from typing import Protocol

from octavia.pronunciation.types import Recognition


class VoiceUnavailable(Exception):
    """The engines cannot run (models missing, load failure). Not the user's fault."""


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str  # "en" or "fr": the language we transcribed in
    language_probability: float
    duration_s: float


@dataclass(frozen=True)
class Speech:
    ogg: bytes  # OGG/Opus, ready for Telegram's sendVoice
    duration_s: float


class SpeechToText(Protocol):
    async def transcribe(self, audio: bytes) -> Transcript: ...
    async def warm_up(self) -> None: ...


class TextToSpeech(Protocol):
    async def synthesize(self, text: str, *, speed: float | None = None) -> Speech: ...
    async def warm_up(self) -> None: ...


class PhonemeRecognizer(Protocol):
    async def recognize(self, audio: bytes) -> Recognition: ...
    async def warm_up(self) -> None: ...


class G2P(Protocol):
    async def phonemize_words(self, words: list[str]) -> list[list[str]]: ...


@dataclass
class PronunciationEngines:
    """Pronunciation drills (V2b): what was said (recognizer) vs what was expected (g2p)."""

    recognizer: PhonemeRecognizer
    g2p: G2P


@dataclass
class VoiceEngines:
    stt: SpeechToText
    tts: TextToSpeech

    async def warm_up(self) -> None:
        """Load both models now, so the first voice note doesn't wait for it."""
        await self.stt.warm_up()
        await self.tts.warm_up()
