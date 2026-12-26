"""Proactive messages (V3, ADR-021): WHEN to text first, and WHAT about. Pure, no I/O.

A scheduler is just "is it due, and not done yet?" asked every minute over persistent state:
    due_job(now, last practice, recent sends, config) → Job | None (+ the reason, for logs)
Python decides what the message is about (select_brief: deterministic, testable); the LLM
only words it (proactive_worker.compose), with templates as the fallback.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from octavia.config import Settings, nudge_time_ok

ContentKind = Literal["followup", "challenge", "expression", "pronounce", "opener", "weekly"]
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class ProactiveConfig:
    enabled: bool
    nudge_time: time
    window: timedelta
    tz: ZoneInfo
    weekly_enabled: bool
    weekly_weekday: int
    active_gap: timedelta
    max_unanswered: int
    backoff_days: int

    @classmethod
    def build(cls, s: Settings, prefs: Mapping[str, str]) -> "ProactiveConfig":
        """Settings are defaults; what the user set with /nudge (app_prefs) wins."""
        nudge_time = s.nudge_time
        if "nudge_time" in prefs:
            parsed = parse_time(prefs["nudge_time"])
            if parsed and nudge_time_ok(parsed, s.nudge_window_minutes):
                nudge_time = parsed
        return cls(
            enabled=prefs.get("nudge_enabled", "1") == "1",
            nudge_time=nudge_time,
            window=timedelta(minutes=s.nudge_window_minutes),
            tz=s.tz,
            weekly_enabled=s.weekly_review_enabled,
            weekly_weekday=s.weekly_review_weekday,
            active_gap=timedelta(minutes=s.session_idle_minutes),
            max_unanswered=s.nudge_max_unanswered,
            backoff_days=s.nudge_backoff_days,
        )


@dataclass(frozen=True)
class SentRecord:
    local_date: date
    job: str
    status: str
    sent_at: datetime | None = None
    content_kind: str | None = None
    target: str | None = None


@dataclass(frozen=True)
class Job:
    kind: Literal["daily", "weekly"]
    dedupe_key: str
    local_date: date


@dataclass(frozen=True)
class Decision:
    job: Job | None
    reason: str


def parse_time(value: str) -> time | None:
    m = re.fullmatch(r"\s*(\d{1,2})[:hH](\d{2})\s*", value)
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        return None
    return time(int(m[1]), int(m[2]))


def due_job(
    now: datetime,
    last_practice_at: datetime | None,
    recent: Sequence[SentRecord],
    cfg: ProactiveConfig,
) -> Decision:
    if not cfg.enabled:
        return Decision(None, "muted")
    local = now.astimezone(cfg.tz)
    d = local.date()
    start = datetime.combine(d, cfg.nudge_time, tzinfo=cfg.tz)
    if not start <= local < start + cfg.window:
        return Decision(None, "outside window")
    if any(r.local_date == d for r in recent):
        return Decision(None, "already handled today")
    kind: Literal["daily", "weekly"] = (
        "weekly" if cfg.weekly_enabled and d.weekday() == cfg.weekly_weekday else "daily"
    )
    if last_practice_at is not None and now - last_practice_at < cfg.active_gap:
        return Decision(None, "mid-conversation")
    if kind == "daily" and last_practice_at and last_practice_at.astimezone(cfg.tz).date() == d:
        return Decision(None, "practiced today")
    sent = [r for r in recent if r.status == "sent" and r.sent_at is not None]
    unanswered = [r for r in sent if r.sent_at > (last_practice_at or EPOCH)]  # type: ignore[operator]
    if len(unanswered) >= cfg.max_unanswered:
        last_sent = max(r.local_date for r in unanswered)
        if (d - last_sent).days < cfg.backoff_days:
            return Decision(None, "backing off (no reply to the last messages)")
    return Decision(Job(kind, f"{kind}:{d.isoformat()}", d), "due")


# --- What to talk about ---------------------------------------------------------------


@dataclass(frozen=True)
class NudgeBrief:
    kind: ContentKind
    target: str | None
    details: Mapping[str, str] = field(default_factory=dict)


OPENER_TOPICS = [
    "something that made them smile today",
    "what they're watching or listening to lately",
    "a tech thing they've been curious about",
    "their plans for the weekend",
    "the best thing they ate this week",
    "something they're learning at work",
    "a place they'd love to travel to",
]

# One hint per analyst category (agents/analyst.py), checked by a test.
CATEGORY_HINTS = {
    "calque": "ask about everyday life (age, habits, how long, feelings), where French sneaks in",
    "tense": "ask about something they did recently or will do soon",
    "preposition": "ask about times and places (where, when, how long)",
    "article": "ask them to describe something they own or want",
    "false_friend": "ask about their work or plans (actually, eventually…)",
    "basic_vocabulary": "ask them to describe something with feeling",
    "collocation": "ask about everyday actions (take, make, do…)",
    "phrasal_idiom": "ask how they dealt with a problem or a change of plans",
    "naturalness": "ask them to tell a short story about their day",
}


def select_brief(
    today: date,
    *,
    facts: Sequence[Mapping[str, object]],
    weaknesses: Sequence[tuple[str, tuple[str, str] | None]],
    expressions: Sequence[Mapping[str, object]],
    sound_rates: Mapping[str, float],
    recent: Sequence[SentRecord],
    pronounce_available: bool,
    followup_max_age_days: int = 7,
) -> NudgeBrief:
    used_targets = {r.target for r in recent if r.target}
    # 1. A due follow-up wins ("How did the interview go?"), once per fact and date.
    due = []
    for f in facts:
        fu = f.get("follow_up_on")
        if not fu:
            continue
        on = date.fromisoformat(str(fu))
        target = f"fact:{f['id']}:{fu}"
        if today - timedelta(days=followup_max_age_days) <= on <= today and target not in (
            used_targets
        ):
            due.append((on, target, str(f["fact"])))
    if due:
        _, target, fact = min(due)
        return NudgeBrief("followup", target, {"fact": fact})

    # 2. Otherwise rotate, never the same kind two days in a row.
    last_kind = next((r.content_kind for r in reversed(recent) if r.content_kind), None)
    last_challenge = next(
        (r.target for r in reversed(recent) if r.content_kind == "challenge"), None
    )
    candidates: list[NudgeBrief] = []
    with_example = [(c, ex) for c, ex in weaknesses if ex]
    if with_example:
        cat, ex = with_example[0]
        if cat == last_challenge and len(with_example) > 1:
            cat, ex = with_example[1]
        assert ex is not None
        candidates.append(
            NudgeBrief(
                "challenge",
                cat,
                {
                    "category": cat,
                    "hint": CATEGORY_HINTS.get(cat, "ask an open question"),
                    "wrong": ex[0],
                    "right": ex[1],
                },
            )
        )
    weak_sounds = sorted(((r, s) for s, r in sound_rates.items() if r >= 0.2), reverse=True)
    if pronounce_available and weak_sounds:
        candidates.append(NudgeBrief("pronounce", weak_sounds[0][1], {"sound": weak_sounds[0][1]}))
    learning = [e for e in expressions if e.get("status") in ("introduced", "practicing")]
    if learning:
        expr = str(learning[today.toordinal() % len(learning)]["expression"])
        candidates.append(NudgeBrief("expression", expr, {"expression": expr}))
    plain_facts = [str(f["fact"]) for f in facts if not f.get("follow_up_on")]
    topic = (
        f"something about this: {plain_facts[today.toordinal() % len(plain_facts)]}"
        if plain_facts and today.toordinal() % 2 == 0
        else OPENER_TOPICS[today.toordinal() % len(OPENER_TOPICS)]
    )
    candidates.append(NudgeBrief("opener", None, {"topic": topic}))
    return next((c for c in candidates if c.kind != last_kind), candidates[-1])


def render_brief(b: NudgeBrief, today: date) -> str:
    """The user turn sent to the LLM: what this text is about (never shown to the user)."""
    day = today.strftime("%A")
    d = b.details
    if b.kind == "followup":
        body = (
            f"Something was planned around now: {d['fact']}. "
            "Ask how it went, warmly, like a friend who remembered."
        )
    elif b.kind == "challenge":
        body = (
            f'They keep tripping on {d["category"]} (e.g. they wrote "{d["wrong"]}" for '
            f'"{d["right"]}"). Start a chat that makes them practise it: {d["hint"]}. '
            "Never mention the mistake or that it's practice."
        )
    elif b.kind == "pronounce":
        body = (
            "Invite them to a 2-minute pronunciation round, playfully. End your question "
            f"with the command: /pronounce {d['sound'].split('_')[0]}"
        )
    elif b.kind == "expression":
        body = (
            f'Use the expression "{d["expression"]}" naturally, in a way that invites them to '
            "use it in their answer."
        )
    else:
        body = f"Open a light chat about {d['topic']}."
    return (
        f"[Text them first. It's {day} evening.] {body} "
        "Under 40 words, and only ONE question, at the very end."
    )


TEMPLATES: dict[str, list[str]] = {
    "followup": [
        "Hey! I was just thinking about you 😊 {fact_q} How did it go?",
        "Okay, I need the update: {fact_q} How did it go?",
    ],
    "challenge": [
        "Hey you! Quick one: what's the best thing you did this week?",
        "Hi! Tell me about your day, what happened that you didn't expect?",
    ],
    "pronounce": [
        "Hey! Got 2 minutes for a quick pronunciation round? /pronounce {sound_cmd} 🎙️",
        "Pronunciation date tonight? 2 minutes, I promise 😄 /pronounce {sound_cmd}",
    ],
    "expression": [
        'Hey! Remember "{expression}"? Tell me about a time it fits your week 😉',
        'Quick challenge: drop "{expression}" into a sentence about your day. What do you get?',
    ],
    "opener": [
        "Hey you 👋 How's your evening going?",
        "Hiii! What's been the highlight of your day so far?",
        "Hey! I just got home and I'm curious, what are you up to tonight?",
    ],
}


def template_text(b: NudgeBrief, today: date) -> str:
    options = TEMPLATES[b.kind]
    tpl = options[today.toordinal() % len(options)]
    fact = b.details.get("fact", "")
    return tpl.format(
        fact_q=f'"{fact}"' if fact else "",
        sound_cmd=b.details.get("sound", "th").split("_")[0],
        expression=b.details.get("expression", ""),
    ).replace("  ", " ")


_FORBIDDEN = re.compile(r"\b(memory|my notes|instructions|reminder|as an ai)\b", re.I)


def validate_nudge(text: str, max_words: int = 45) -> str | None:
    """The LLM's text, cleaned, or None (→ template): short, one question, no leaks.

    Several questions (a habit of small models): keep everything up to the first one.
    """
    t = text.strip().strip('"').strip()
    if t.count("?") > 1:
        t = t[: t.index("?") + 1]
    if (
        not t
        or "💡" in t
        or "\n\n" in t
        or len(t.split()) > max_words
        or t.count("?") != 1
        or _FORBIDDEN.search(t)
    ):
        return None
    return t


# --- Weekly review (templates only: the numbers come from Python, so they can't be made up) --


@dataclass(frozen=True)
class WeekStats:
    days_practiced: int
    sessions: int
    words: int
    error_rates: tuple[float, ...]
    expressions_new: int
    expressions_reused: int
    pron_tries: int
    pron_avg: float | None
    top_weakness: str | None


def render_weekly(w: WeekStats) -> str:
    lines = [
        f"Your week with me 📅: {w.days_practiced}/7 days, {w.sessions} chats, {w.words} words"
    ]
    if len(w.error_rates) >= 2:
        first, last = w.error_rates[0], w.error_rates[-1]
        trend = "fewer mistakes 🎉" if last < first * 0.85 else "steady"
        if last > first * 1.15:
            trend = "a few more slips, no stress"
        lines.append(f"Mistakes per 100 words: {first:.1f} → {last:.1f} ({trend})")
    if w.expressions_new or w.expressions_reused:
        lines.append(
            f"Expressions: {w.expressions_new} new, you reused {w.expressions_reused} yourself"
        )
    if w.pron_tries and w.pron_avg is not None:
        lines.append(f"Pronunciation: {w.pron_tries} tries, avg {round(100 * w.pron_avg)} %")
    if w.top_weakness:
        lines.append(f"Next week's focus: {w.top_weakness.replace('_', ' ')}")
    lines.append("")
    lines.append("What do you want to talk about more next week?")
    return "\n".join(lines)


def week_stats(raw: Mapping[str, object], tz: ZoneInfo, top_weakness: str | None) -> WeekStats:
    times = raw.get("user_message_times") or []
    uses = raw.get("expression_uses") or {}
    assert isinstance(times, list) and isinstance(uses, dict)
    return WeekStats(
        days_practiced=len({t.astimezone(tz).date() for t in times}),
        sessions=int(raw.get("sessions") or 0),  # type: ignore[call-overload]
        words=int(raw.get("words") or 0),  # type: ignore[call-overload]
        error_rates=tuple(raw.get("error_rates") or ()),  # type: ignore[arg-type]
        expressions_new=int(uses.get("introduced", 0)),
        expressions_reused=int(uses.get("reused", 0)),
        pron_tries=int(raw.get("pron_tries") or 0),  # type: ignore[call-overload]
        pron_avg=raw.get("pron_avg"),  # type: ignore[arg-type]
        top_weakness=top_weakness,
    )
