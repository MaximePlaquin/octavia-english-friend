from octavia.audio.fake import FakeSTT, FakeTTS
from octavia.audio.types import VoiceEngines
from octavia.bot.guards import is_voice_too_long
from octavia.bot.handlers import voice_text
from octavia.core.voice import handle_user_voice
from octavia.memory import repo_messages

TIP_REPLY = (
    "Nice, the office sounds busy! Mine was quiet today. What did you work on?\n\n"
    '💡 A native would say: "I went to the office." Short and natural.'
)


async def test_voice_turn_ok_stores_voice_and_speaks_body_only(ctx, fake) -> None:
    stt, tts = FakeSTT("I go to the office today"), FakeTTS()
    ctx.voice = VoiceEngines(stt, tts)
    fake.replies = [TIP_REPLY]
    turn = await handle_user_voice(ctx, b"ogg", "telegram", telegram_message_id=7)

    assert turn.status == "ok" and turn.transcript == "I go to the office today"
    assert turn.reply is not None and turn.reply.text == TIP_REPLY  # text keeps the tip
    assert turn.speech is not None
    assert tts.calls == [
        "Nice, the office sounds busy! Mine was quiet today. What did you work on?"
    ]
    rows = await repo_messages.session_messages(ctx.db, turn.reply.session_id)
    user = [r for r in rows if r["role"] == "user"]
    assert user[-1]["content"] == "I go to the office today"
    row = await (
        await ctx.db.execute(
            "select input_type from messages where content = ?", (user[-1]["content"],)
        )
    ).fetchone()
    assert row[0] == "voice"


async def test_voice_disabled_or_unavailable(ctx, fake) -> None:
    assert (await handle_user_voice(ctx, b"x", "telegram")).status == "disabled"
    ctx.voice = VoiceEngines(FakeSTT(fail=True), FakeTTS())
    assert (await handle_user_voice(ctx, b"x", "telegram")).status == "unavailable"
    assert fake.requests == []  # no LLM call when we could not hear the user


async def test_voice_silence_is_not_sent_to_the_llm(ctx, fake) -> None:
    ctx.voice = VoiceEngines(FakeSTT("   "), FakeTTS())
    assert (await handle_user_voice(ctx, b"x", "telegram")).status == "not_heard"
    assert fake.requests == []


async def test_tts_failure_still_returns_the_text_reply(ctx) -> None:
    ctx.voice = VoiceEngines(FakeSTT(), FakeTTS(fail=True))
    turn = await handle_user_voice(ctx, b"x", "telegram")
    assert turn.status == "ok" and turn.reply is not None and turn.speech is None


async def test_no_speech_when_the_reply_is_an_error(ctx, fake) -> None:
    from octavia.llm.errors import LLMError

    fake.error = LLMError("down")
    tts = FakeTTS()
    ctx.voice = VoiceEngines(FakeSTT(), tts)
    turn = await handle_user_voice(ctx, b"x", "telegram")
    assert turn.reply is not None and turn.reply.status == "error"
    assert turn.speech is None and tts.calls == []


def test_voice_guard_and_text() -> None:
    assert not is_voice_too_long(60, 100_000, 120, 5_000_000)
    assert is_voice_too_long(121, 100_000, 120, 5_000_000)
    assert is_voice_too_long(10, 6_000_000, 120, 5_000_000)
    assert not is_voice_too_long(None, None, 120, 5_000_000)
    assert voice_text("hi there", "Hey!") == "🎙️ You said: hi there\n\nHey!"
