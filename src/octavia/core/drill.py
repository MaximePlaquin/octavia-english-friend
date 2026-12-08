"""Pronunciation drills (V2b, ADR-020): read a sentence aloud, get feedback on your sounds.

    /pronounce ─▶ sentence + Octavia's voice reading it
    voice note ─▶ Whisper (did you read the right sentence?) ─▶ phonemes vs espeak ─▶ feedback
                  └─ clearly something else (a normal voice message)? the drill pauses and the
                     note goes to the conversation, with the same transcript (no second STT).

Per sentence: up to `tries_per_sentence` tries, then the next one; `round_size` sentences per
round. State lives in SQLite (survives restarts), expires after a TTL. No LLM anywhere: 0 €.
"""

import asyncio
import difflib
import random
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

import structlog

from octavia.audio.types import Speech, VoiceUnavailable
from octavia.context import AppContext
from octavia.core.voice import VoiceTurn, handle_user_voice
from octavia.memory import repo_pronunciation as repo
from octavia.memory.db import transaction
from octavia.memory.repo_sessions import Channel
from octavia.pronunciation.assess import normalize_word
from octavia.pronunciation.bank import by_id, load_bank, words_of
from octavia.pronunciation.confusions import ALIASES, load_confusions, resolve_alias
from octavia.pronunciation.feedback import demo_text, render_feedback, round_summary
from octavia.pronunciation.pipeline import evaluate, expected_for
from octavia.pronunciation.select import pick_sentence, sound_miss_rates
from octavia.pronunciation.types import Sentence

log = structlog.get_logger()

DrillStatus = Literal[
    "started", "resent", "retry", "next", "round_done", "not_heard", "misread",
    "fallthrough", "stopped", "unavailable", "unknown_sound", "no_drill",
]  # fmt: skip

OFF_REPLY = (
    "Pronunciation drills need the phoneme model 🎙️ "
    "(run `uv run octavia-voice setup` on the computer, then restart me)."
)
NOT_HEARD_REPLY = "Hmm, I couldn't catch that 🎧 Try again a bit closer to the mic?"
STOPPED_REPLY = "Drill stopped 👌 Just talk to me whenever you want!"
NO_DRILL_REPLY = "No drill running right now. /pronounce to start one 🎙️"
EVENTS_WINDOW = timedelta(days=90)


@dataclass(frozen=True)
class DrillOut:
    """One message to send, in order: text and/or a voice note."""

    text: str | None = None
    speech: Speech | None = None


@dataclass(frozen=True)
class DrillTurn:
    status: DrillStatus
    outputs: tuple[DrillOut, ...] = ()
    transcript: str | None = None
    voice: VoiceTurn | None = None  # "fallthrough": the conversation's answer


def similarity(transcript: str, sentence: str) -> float:
    a = [normalize_word(w) for w in words_of(transcript)]
    b = [normalize_word(w) for w in words_of(sentence)]
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0


async def _speak(ctx: AppContext, text: str, speed: float | None = None) -> Speech | None:
    if ctx.voice is None:
        return None
    try:
        return await ctx.voice.tts.synthesize(text, speed=speed)
    except Exception:  # the drill still works in text
        log.exception("drill.tts_failed")
        return None


async def _present(ctx: AppContext, sentence: Sentence, intro: str) -> list[DrillOut]:
    labels = [load_confusions()[t].label for t in sentence.targets]
    text = f'{intro}\n\n"{sentence.text}"\n\n(Focus: {", ".join(labels)})'
    return [DrillOut(text), DrillOut(speech=await _speak(ctx, sentence.text))]


async def _pick(ctx: AppContext, requested: str | None) -> Sentence:
    now = ctx.clock.now()
    events = await repo.sound_events(ctx.db, now - EVENTS_WINDOW)
    rates = sound_miss_rates(events, now, ctx.settings.pronounce_half_life_days)
    recent = await repo.recent_sentence_ids(ctx.db)
    rng = random.Random(now.timestamp())
    return pick_sentence(
        load_bank(),
        rates,
        rng=rng,
        recent_ids=recent,
        requested=requested,
        explore=ctx.settings.pronounce_explore,
    )


_warmups: set[asyncio.Task[None]] = set()  # keep references: asyncio only holds weak ones


def _warm_up(ctx: AppContext) -> None:
    """Load the phoneme model while the user listens and records (~1 s, hidden)."""
    assert ctx.pronunciation is not None

    async def run() -> None:
        try:
            await ctx.pronunciation.recognizer.warm_up()  # type: ignore[union-attr]
        except Exception:
            log.exception("drill.warmup_failed")

    task = asyncio.create_task(run())
    _warmups.add(task)
    task.add_done_callback(_warmups.discard)


async def _active(ctx: AppContext, channel: Channel):  # noqa: ANN202 - aiosqlite.Row | None
    now = ctx.clock.now()
    cutoff = now - timedelta(minutes=ctx.settings.pronounce_ttl_minutes)
    await repo.expire_stale(ctx.db, cutoff, now)
    return await repo.get_active(ctx.db, channel)


async def stop_drill(ctx: AppContext, channel: Channel, reason: str) -> bool:
    row = await repo.get_active(ctx.db, channel)
    if row is None:
        return False
    await repo.end_drill(ctx.db, row["id"], "stopped", reason, ctx.clock.now())
    return True


async def start_drill(ctx: AppContext, channel: Channel, arg: str = "") -> DrillTurn:
    """/pronounce [sound | stop | skip]."""
    arg = arg.strip().lower()
    if arg == "stop":
        stopped = await stop_drill(ctx, channel, "user_stop")
        return DrillTurn("stopped", (DrillOut(STOPPED_REPLY if stopped else NO_DRILL_REPLY),))
    if ctx.pronunciation is None or ctx.voice is None:
        return DrillTurn("unavailable", (DrillOut(OFF_REPLY),))
    requested = None
    if arg and arg != "skip":
        requested = resolve_alias(arg)
        if requested is None:
            names = ", ".join(sorted(ALIASES))
            return DrillTurn("unknown_sound", (DrillOut(f"I know these sounds: {names} 🙂"),))

    _warm_up(ctx)
    now = ctx.clock.now()
    active = await _active(ctx, channel)
    if active is not None and arg == "skip":
        return await _advance(ctx, active, [])
    if active is not None and requested is None:
        sentence = by_id(active["sentence_id"])
        if sentence is not None:
            outs = await _present(ctx, sentence, "Here it is again 👇")
            return DrillTurn("resent", tuple(outs))
    if active is not None:
        await repo.end_drill(ctx.db, active["id"], "stopped", "restarted", now)

    sentence = await _pick(ctx, requested)
    await repo.start_drill(
        ctx.db, channel, sentence.id, ctx.settings.pronounce_round_size, requested, now
    )
    intro = (
        f"Pronunciation time! 🎙️ {ctx.settings.pronounce_round_size} sentences. "
        "Listen to me, then send me a voice note reading this:"
    )
    log.info("drill.started", sentence=sentence.id, requested=requested)
    return DrillTurn("started", tuple(await _present(ctx, sentence, intro)))


async def _advance(ctx: AppContext, drill, outs: list[DrillOut]) -> DrillTurn:  # noqa: ANN001
    """Move to the next sentence, or close the round."""
    now = ctx.clock.now()
    if drill["item_index"] >= drill["round_size"]:
        scores = await repo.drill_item_scores(ctx.db, drill["id"])
        weak = await repo.drill_reported_sounds(ctx.db, drill["id"])
        labels = [load_confusions()[s].label for s in weak if s in load_confusions()]
        await repo.end_drill(ctx.db, drill["id"], "done", "round_done", now)
        outs.append(DrillOut(round_summary(scores, labels)))
        log.info("drill.round_done", items=len(scores))
        return DrillTurn("round_done", tuple(outs))
    sentence = await _pick(ctx, drill["requested_sound"])
    await repo.update_drill(
        ctx.db,
        drill["id"],
        now,
        sentence_id=sentence.id,
        item_index=drill["item_index"] + 1,
        tries_on_item=0,
        misreads_on_item=0,
    )
    outs.extend(await _present(ctx, sentence, f"Sentence {drill['item_index'] + 1} 👇"))
    return DrillTurn("next", tuple(outs))


async def handle_drill_voice(
    ctx: AppContext,
    audio: bytes,
    channel: Channel,
    *,
    telegram_message_id: int | None = None,
) -> DrillTurn:
    """A voice note while a drill may be running. "no_drill": use the normal voice path."""
    if ctx.pronunciation is None or ctx.voice is None:
        return DrillTurn("no_drill")
    drill = await _active(ctx, channel)
    if drill is None:
        return DrillTurn("no_drill")
    sentence = by_id(drill["sentence_id"])
    if sentence is None:  # removed from the bank: forget this drill
        await repo.end_drill(ctx.db, drill["id"], "stopped", "unknown_sentence", ctx.clock.now())
        return DrillTurn("no_drill")
    s = ctx.settings

    try:
        transcript = (await ctx.voice.stt.transcribe(audio)).text
    except VoiceUnavailable:
        return DrillTurn("unavailable", (DrillOut(OFF_REPLY),))
    if not transcript.split():
        return DrillTurn("not_heard", (DrillOut(NOT_HEARD_REPLY),))

    sim = similarity(transcript, sentence.text)
    now = ctx.clock.now()
    if sim < s.pronounce_off_target_similarity and len(transcript.split()) >= 4:
        # Not a reading: a normal message. Pause the drill, answer as usual.
        await repo.end_drill(ctx.db, drill["id"], "stopped", "off_target", now)
        log.info("drill.fallthrough", similarity=round(sim, 2))
        turn = await handle_user_voice(
            ctx, audio, channel, telegram_message_id=telegram_message_id, transcript=transcript
        )
        return DrillTurn("fallthrough", transcript=transcript, voice=turn)
    if sim < s.pronounce_misread_similarity and drill["misreads_on_item"] < 1:
        await repo.update_drill(
            ctx.db,
            drill["id"],
            now,
            sentence_id=drill["sentence_id"],
            item_index=drill["item_index"],
            tries_on_item=drill["tries_on_item"],
            misreads_on_item=drill["misreads_on_item"] + 1,
        )
        text = f'Hmm, I think you read something else 🙂 Try this one:\n\n"{sentence.text}"'
        return DrillTurn("misread", (DrillOut(f"🎙️ I heard: {transcript}\n\n{text}"),), transcript)

    # Assess the sounds.
    t0 = time.perf_counter()
    try:
        rec = await ctx.pronunciation.recognizer.recognize(audio)
        words = words_of(sentence.text)
        expected = expected_for(
            sentence.text, await ctx.pronunciation.g2p.phonemize_words(words), sentence.ipa
        )
    except VoiceUnavailable:
        return DrillTurn("unavailable", (DrillOut(OFF_REPLY),))
    assessment = evaluate(
        expected,
        rec,
        targets=sentence.targets,
        max_issues=s.pronounce_max_issues,
        pass_score=s.pronounce_pass_score,
        min_confidence=s.pronounce_min_confidence,
    )
    try_no = drill["tries_on_item"] + 1
    last_try = assessment.passed or try_no >= s.pronounce_tries_per_sentence
    async with transaction(ctx.db):
        attempt_id = await repo.record_attempt(
            ctx.db,
            drill,
            sentence.text,
            try_no,
            "assessed",
            now,
            similarity=round(sim, 3),
            transcript=transcript,
            assessment=assessment,
            audio_s=rec.audio_s,
            model=rec.model,
            analysis_ms=int((time.perf_counter() - t0) * 1000),
        )
        if not last_try:
            await repo.update_drill(
                ctx.db,
                drill["id"],
                now,
                sentence_id=drill["sentence_id"],
                item_index=drill["item_index"],
                tries_on_item=try_no,
                misreads_on_item=drill["misreads_on_item"],
                commit=False,
            )
    log.info(
        "drill.assessed",
        sentence=sentence.id,
        try_no=try_no,
        score=assessment.score,
        issues=[i.confusion.key for i in assessment.issues],
    )
    feedback = render_feedback(assessment, last_try=last_try, variant=attempt_id)
    outs = [DrillOut(f"🎙️ I heard: {transcript}\n\n{feedback}")]
    if assessment.issues:
        demo = await _speak(ctx, demo_text(assessment.issues[0]), s.pronounce_slow_speed)
        if demo is not None:
            outs.append(DrillOut(speech=demo))
    if not last_try:
        return DrillTurn("retry", tuple(outs), transcript)
    return await _advance(ctx, drill, outs)
