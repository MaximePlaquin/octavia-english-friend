"""One voice turn: audio in → transcript → Octavia (same path as text) → audio out.

    voice note ──STT──▶ transcript ──handle_user_text──▶ reply ──TTS──▶ voice note
                         (stored as input_type='voice', so the analyst sees it too)

Each stage degrades on its own: no STT → ask for text; no TTS → the reply goes as text only.
The speech engines are local (0 €); only the tutor LLM call costs money, as for text.
"""

from dataclasses import dataclass
from typing import Literal

import structlog

from octavia.agents.tutor import split_tip
from octavia.audio.text import clean_for_speech
from octavia.audio.types import Speech, VoiceUnavailable
from octavia.context import AppContext
from octavia.core.orchestrator import Reply, handle_user_text
from octavia.memory.repo_sessions import Channel

log = structlog.get_logger()

VoiceStatus = Literal["ok", "disabled", "unavailable", "not_heard", "stt_error"]


@dataclass(frozen=True)
class VoiceTurn:
    status: VoiceStatus
    transcript: str | None = None
    reply: Reply | None = None
    speech: Speech | None = None  # None: send the reply as text only


async def handle_user_voice(
    ctx: AppContext,
    audio: bytes,
    channel: Channel,
    *,
    telegram_message_id: int | None = None,
    transcript: str | None = None,
) -> VoiceTurn:
    """`transcript`: already transcribed (by a drill that handed the note over): no second STT."""
    if ctx.voice is None:
        return VoiceTurn("disabled")
    if transcript is None:
        try:
            transcript = (await ctx.voice.stt.transcribe(audio)).text
        except VoiceUnavailable as exc:
            log.error("voice.unavailable", error=str(exc))
            return VoiceTurn("unavailable")
        except Exception:
            log.exception("voice.stt_failed")
            return VoiceTurn("stt_error")
    if len(transcript.split()) == 0:
        return VoiceTurn("not_heard")

    reply = await handle_user_text(
        ctx,
        transcript,
        channel,
        input_type="voice",
        telegram_message_id=telegram_message_id,
    )
    speech = None
    if reply.status in ("ok", "truncated"):
        body, _tip = split_tip(reply.text)  # the 💡 tip is for reading, not for hearing
        spoken = clean_for_speech(body, ctx.settings.tts_max_chars)
        if spoken:
            try:
                speech = await ctx.voice.tts.synthesize(spoken)
            except Exception:  # a TTS failure must not cost the user the reply
                log.exception("voice.tts_failed")
    return VoiceTurn("ok", transcript, reply, speech)
