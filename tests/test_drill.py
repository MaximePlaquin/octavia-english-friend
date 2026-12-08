import pytest

from octavia.audio.fake import FakeG2P, FakePhonemeRecognizer, FakeSTTScript, FakeTTS
from octavia.audio.types import PronunciationEngines, VoiceEngines
from octavia.core import drill as drill_mod
from octavia.core.drill import handle_drill_voice, similarity, start_drill, stop_drill
from octavia.memory import repo_pronunciation as repo
from octavia.pronunciation.bank import load_bank
from octavia.pronunciation.types import Sentence

SENT = Sentence("t-01", "I think this ship is full.", ("th_voiceless",))
SENT2 = Sentence("t-02", "He has a huge house.", ("h_dropped",))
G2P = FakeG2P(
    {
        "i": "aɪ", "think": "θ ˈɪ ŋ k", "this": "ð ɪ s", "ship": "ʃ ˈɪ p", "is": "ɪ z",
        "full": "f ˈʊ l", "he": "h iː", "has": "h ɐ z", "a": "ɐ", "huge": "h j ˈuː dʒ",
        "house": "h ˈaʊ s",
    }
)  # fmt: skip
CLEAN = "aɪ θ ɪ ŋ k ð ɪ s ʃ ɪ p ɪ z f ʊ l"
TH_AS_S = "aɪ s ɪ ŋ k ð ɪ s ʃ ɪ p ɪ z f ʊ l"
CLEAN2 = "h iː h æ z ɐ h j uː dʒ h aʊ s"


@pytest.fixture
def setup(ctx, monkeypatch):
    """A drill context with fakes; the bank is reduced to two sentences, in order."""
    bank = [SENT, SENT2]
    monkeypatch.setattr(drill_mod, "load_bank", lambda: tuple(bank))
    monkeypatch.setattr(drill_mod, "by_id", lambda i: next((s for s in bank if s.id == i), None))

    def make(transcripts: list[str], phones: list[str], round_size: int = 2):
        stt, tts = FakeSTTScript(transcripts), FakeTTS()
        script = list(phones)
        rec = FakePhonemeRecognizer(lambda _: script.pop(0) if len(script) > 1 else script[0])
        ctx.voice = VoiceEngines(stt, tts)
        ctx.pronunciation = PronunciationEngines(rec, G2P)
        ctx.settings = ctx.settings.model_copy(
            update={"pronounce_round_size": round_size, "pronounce_explore": 0.0}
        )
        return stt, tts, rec

    return make


async def test_start_sends_sentence_and_reference_voice(ctx, setup) -> None:
    _, tts, _ = setup(["x"], [CLEAN])
    turn = await start_drill(ctx, "telegram", "th")
    assert turn.status == "started"
    assert SENT.text in (turn.outputs[0].text or "") and turn.outputs[1].speech is not None
    assert tts.calls == [SENT.text]
    assert (await repo.get_active(ctx.db, "telegram"))["sentence_id"] == "t-01"


async def test_clean_reading_passes_then_round_ends(ctx, setup, fake) -> None:
    setup(["I think this ship is full", "He has a huge house"], [CLEAN, CLEAN2])
    await start_drill(ctx, "telegram", "th")
    t1 = await handle_drill_voice(ctx, b"a", "telegram")
    assert t1.status == "next" and "Score: 100 %" in (t1.outputs[0].text or "")
    assert SENT2.text in (t1.outputs[1].text or "")
    t2 = await handle_drill_voice(ctx, b"b", "telegram")
    assert t2.status == "round_done" and "2/2 clean" in (t2.outputs[-1].text or "")
    assert await repo.get_active(ctx.db, "telegram") is None
    assert fake.requests == []  # drills never call the LLM: 0 €


async def test_mistake_gives_feedback_and_slow_demo_then_moves_on(ctx, setup) -> None:
    _, tts, _ = setup(["I think this ship is full"], [TH_AS_S])
    await start_drill(ctx, "telegram", "th")
    t1 = await handle_drill_voice(ctx, b"a", "telegram")
    assert t1.status == "retry"
    assert '🎯 "think"' in (t1.outputs[0].text or "") and t1.outputs[1].speech is not None
    assert tts.calls[-1] == "sink... think. think." and tts.speeds[-1] == 0.8
    t2 = await handle_drill_voice(ctx, b"a", "telegram")  # 2nd failed try → next sentence
    assert t2.status == "next"
    events = await repo.sound_events(ctx.db, ctx.clock.now().replace(year=2000))
    assert sum(1 for s, ok, _ in events if s == "th_voiceless" and not ok) == 2


async def test_misread_then_offtarget_fallthrough(ctx, setup, fake) -> None:
    stt, _, rec = setup(
        ["I like this boat a lot", "Yesterday my boss told me we need more coffee"], [CLEAN]
    )
    await start_drill(ctx, "telegram", "th")
    t1 = await handle_drill_voice(ctx, b"a", "telegram")
    assert t1.status == "misread" and rec.calls == 0
    t2 = await handle_drill_voice(ctx, b"b", "telegram", telegram_message_id=5)
    assert t2.status == "fallthrough" and t2.voice is not None and t2.voice.status == "ok"
    assert len(stt.calls) == 2  # the conversation reused the drill's transcript
    assert len(fake.requests) == 1
    assert await repo.get_active(ctx.db, "telegram") is None


async def test_not_heard_and_no_drill(ctx, setup) -> None:
    setup(["   "], [CLEAN])
    assert (await handle_drill_voice(ctx, b"a", "telegram")).status == "no_drill"
    await start_drill(ctx, "telegram", "")
    assert (await handle_drill_voice(ctx, b"a", "telegram")).status == "not_heard"


async def test_ttl_expiry_and_stop_and_resend(ctx, setup, clock) -> None:
    setup(["I think this ship is full"], [CLEAN])
    await start_drill(ctx, "telegram", "th")
    assert (await start_drill(ctx, "telegram", "")).status == "resent"
    clock.advance(minutes=16)
    assert (await handle_drill_voice(ctx, b"a", "telegram")).status == "no_drill"
    await start_drill(ctx, "telegram", "th")
    assert await stop_drill(ctx, "telegram", "new_session")
    assert (await start_drill(ctx, "telegram", "stop")).status == "stopped"


async def test_unavailable_and_unknown_sound(ctx, setup) -> None:
    assert (await start_drill(ctx, "telegram", "")).status == "unavailable"
    setup(["x"], [CLEAN])
    assert (await start_drill(ctx, "telegram", "xyz")).status == "unknown_sound"


async def test_drill_survives_a_restart(ctx, setup) -> None:
    setup(["I think this ship is full"], [CLEAN])
    await start_drill(ctx, "telegram", "th")
    drill_mod._warmups.clear()  # a new process: nothing in memory, the state is in SQLite
    assert (await handle_drill_voice(ctx, b"a", "telegram")).status == "next"


def test_similarity() -> None:
    assert similarity("I think this ship is full", "I think this ship is full.") == 1.0
    assert similarity("hello there", "I think this ship is full.") < 0.25
    assert len(load_bank()) >= 30
