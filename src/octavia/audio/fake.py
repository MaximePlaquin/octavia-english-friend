"""Fake voice engines for tests: no models, no CPU, deterministic."""

from collections.abc import Callable

from octavia.audio.types import Speech, Transcript, VoiceUnavailable
from octavia.pronunciation.phones import heard_from_tokens
from octavia.pronunciation.types import Recognition


class FakeSTT:
    def __init__(self, text: str = "I went to the office today", *, fail: bool = False) -> None:
        self.text, self.fail = text, fail
        self.calls: list[bytes] = []

    async def warm_up(self) -> None:
        pass

    async def transcribe(self, audio: bytes) -> Transcript:
        self.calls.append(audio)
        if self.fail:
            raise VoiceUnavailable("fake STT down")
        return Transcript(self.text, "en", 0.99, 3.0)


class FakeTTS:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[str] = []
        self.speeds: list[float | None] = []

    async def warm_up(self) -> None:
        pass

    async def synthesize(self, text: str, *, speed: float | None = None) -> Speech:
        self.calls.append(text)
        self.speeds.append(speed)
        if self.fail:
            raise RuntimeError("fake TTS crashed")
        return Speech(b"OggS-fake", 2.0)


class FakeSTTScript(FakeSTT):
    """Returns the given transcripts in order (the last one repeats)."""

    def __init__(self, texts: list[str]) -> None:
        super().__init__(texts[0])
        self.texts = list(texts)

    async def transcribe(self, audio: bytes) -> Transcript:
        self.text = self.texts.pop(0) if len(self.texts) > 1 else self.texts[0]
        return await super().transcribe(audio)


class FakePhonemeRecognizer:
    """`phones`: IPA tokens heard (space-separated string), or a function of the audio bytes."""

    def __init__(self, phones: str | Callable[[bytes], str] = "", *, fail: bool = False) -> None:
        self.phones, self.fail = phones, fail
        self.calls = 0

    async def warm_up(self) -> None:
        pass

    async def recognize(self, audio: bytes) -> Recognition:
        self.calls += 1
        if self.fail:
            raise VoiceUnavailable("fake recognizer down")
        text = self.phones(audio) if callable(self.phones) else self.phones
        tokens = [(t, 0.9, 0.0, 0.0) for t in text.split()]
        return Recognition(heard_from_tokens(tokens), 3.0, 5, "fake")


class FakeG2P:
    """Word → IPA tokens (with stress marks), e.g. {"think": "θ ˈɪ ŋ k"}."""

    def __init__(self, table: dict[str, str]) -> None:
        self.table = {k.lower(): v for k, v in table.items()}

    async def phonemize_words(self, words: list[str]) -> list[list[str]]:
        return [self.table.get(w.lower(), "ə").split() for w in words]
