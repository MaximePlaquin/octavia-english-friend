"""Fake voice engines for tests: no models, no CPU, deterministic."""

from octavia.audio.types import Speech, Transcript, VoiceUnavailable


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

    async def warm_up(self) -> None:
        pass

    async def synthesize(self, text: str) -> Speech:
        self.calls.append(text)
        if self.fail:
            raise RuntimeError("fake TTS crashed")
        return Speech(b"OggS-fake", 2.0)
