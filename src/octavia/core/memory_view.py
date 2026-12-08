"""Read-only views of the learner's memory.

- render_report(): the detailed view for the dev CLI (/memory).
- render_summary(): the compact (~200 tokens) text that V1c will add to Octavia's prompt.
  Deterministic and without timestamps, so it can sit in the cached prefix for a whole session.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import aiosqlite

from octavia.config import Settings
from octavia.core.tokens import estimate_tokens
from octavia.memory import repo_memory
from octavia.metrics.weakness import decayed_scores

EVENT_WINDOW = timedelta(days=180)  # older errors weigh < 2^-12 at a 14-day half-life


@dataclass(frozen=True)
class Weakness:
    category: str
    score: float
    example: tuple[str, str] | None


@dataclass
class MemorySnapshot:
    weaknesses: list[Weakness] = field(default_factory=list)
    expressions: list[aiosqlite.Row] = field(default_factory=list)
    facts: list[aiosqlite.Row] = field(default_factory=list)
    metrics: list[aiosqlite.Row] = field(default_factory=list)


async def load_snapshot(
    db: aiosqlite.Connection, now: datetime, settings: Settings
) -> MemorySnapshot:
    events = await repo_memory.error_events(db, now - EVENT_WINDOW)
    scores = decayed_scores(events, now, settings.weakness_half_life_days)
    examples = await repo_memory.latest_error_examples(db)
    weaknesses = [
        Weakness(c, round(v, 2), examples.get(c))
        for c, v in sorted(scores.items(), key=lambda kv: -kv[1])
    ]
    return MemorySnapshot(
        weaknesses=weaknesses,
        expressions=await repo_memory.expressions(db),
        facts=await repo_memory.facts(db),
        metrics=await repo_memory.recent_metrics(db),
    )


def render_report(snap: MemorySnapshot) -> str:
    lines = ["Weak spots (decayed score):"]
    for w in snap.weaknesses or []:
        ex = f'  e.g. "{w.example[0]}" → "{w.example[1]}"' if w.example else ""
        lines.append(f"  {w.category:17} {w.score:5.2f}{ex}")
    if not snap.weaknesses:
        lines.append("  (none yet)")
    lines.append("Expressions:")
    for e in snap.expressions[:15]:
        lines.append(f"  [{e['status']:10}] {e['expression']} = {e['meaning_fr'] or ''}")
    if not snap.expressions:
        lines.append("  (none yet)")
    lines.append("Personal facts:")
    for f in snap.facts:
        due = f"  (follow up {f['follow_up_on']})" if f["follow_up_on"] else ""
        lines.append(f"  [{f['id']}] {f['fact']}{due}")
    if not snap.facts:
        lines.append("  (none yet)")
    lines.append("Last sessions:")
    for m in snap.metrics:
        per100 = m["errors_per_100_words"]
        lines.append(
            f"  #{m['session_id']}: {m['user_words']} words, "
            f"errors/100w={'–' if per100 is None else per100}, "
            f"MATTR={'–' if m['mattr'] is None else m['mattr']}, "
            f"French={round(100 * m['french_share'])}%"
        )
    return "\n".join(lines)


def _fact_line(fact: str, follow_up_on: str | None, today: date | None) -> str:
    """Due dates are compared HERE, in Python: a small model is unreliable with dates."""
    if not follow_up_on:
        return fact
    if today is None:
        return f"{fact} (follow up on {follow_up_on})"
    due = date.fromisoformat(follow_up_on)
    if due <= today:
        return f"{fact} (due now: ask how it went)"
    return f"{fact} (coming up on {due.strftime('%b')} {due.day})"


def render_summary(
    snap: MemorySnapshot, max_tokens: int = 200, *, today: date | None = None
) -> str:
    """Compact memory for the tutor prompt (V1c). Items are dropped until it fits."""
    weak = [
        f"{w.category}" + (f' ("{w.example[0]}" → "{w.example[1]}")' if w.example else "")
        for w in snap.weaknesses[:3]
    ]
    order = {"practicing": 0, "introduced": 1, "acquired": 2}
    exprs = [
        e["expression"]
        for e in sorted(snap.expressions, key=lambda e: order[e["status"]])
        if e["status"] != "acquired"
    ][:5]
    facts = [_fact_line(f["fact"], f["follow_up_on"], today) for f in snap.facts[:5]]

    def build() -> str:
        parts = []
        if weak:
            parts.append("Their recurring mistakes: " + "; ".join(weak) + ".")
        if exprs:
            parts.append("Expressions to reuse naturally: " + ", ".join(exprs) + ".")
        if facts:
            parts.append("About them: " + " ".join(facts))
        return "\n".join(parts)

    text = build()
    while estimate_tokens(text) > max_tokens and (facts or exprs or weak):
        (facts or exprs or weak).pop()
        text = build()
    return text


def render_session_memory(snap: MemorySnapshot, today: date) -> str:
    """The block appended after the persona for a whole session (system_volatile, ADR-018).
    Deterministic: same snapshot + same date → same bytes (prompt cache)."""
    summary = render_summary(snap, today=today)
    return (
        "# What you remember about them\n"
        f"Today is {today.strftime('%A')} {today.isoformat()}.\n"
        + (summary or "(Nothing yet: you're just getting to know each other.)")
    )


def render_stats(
    snap: MemorySnapshot, spent_day_micros: int, spent_month_micros: int, settings: Settings
) -> str:
    """/stats: a short plain-text progress report."""
    lines = ["📊 Your progress"]
    if snap.weaknesses:
        lines.append("Weak spots right now:")
        for w in snap.weaknesses[:3]:
            ex = f': "{w.example[0]}" → "{w.example[1]}"' if w.example else ""
            lines.append(f"• {w.category.replace('_', ' ')}{ex}")
    else:
        lines.append("Weak spots: not enough data yet.")
    counts = {"introduced": 0, "practicing": 0, "acquired": 0}
    for e in snap.expressions:
        counts[e["status"]] += 1
    lines.append(
        f"Expressions: {counts['acquired']} acquired · {counts['practicing']} practicing · "
        f"{counts['introduced']} new"
    )
    rates = [m["errors_per_100_words"] for m in reversed(snap.metrics)]
    known = [r for r in rates if r is not None]
    if known:
        trend = "steady"
        if len(known) >= 2 and known[-1] < known[0] * 0.85:
            trend = "improving 🎉"
        elif len(known) >= 2 and known[-1] > known[0] * 1.15:
            trend = "rising"
        lines.append(
            "Errors per 100 words (last sessions): "
            + " → ".join(f"{r:.1f}" for r in known)
            + f" ({trend})"
        )
        shares = [m["french_share"] for m in snap.metrics]
        lines.append(f"French used: {round(100 * sum(shares) / len(shares))} %")
    lines.append(
        f"Budget: {spent_day_micros / 1e6:.3f} € today / {settings.budget_daily_eur} € · "
        f"{spent_month_micros / 1e6:.2f} € this month / {settings.budget_monthly_eur} €"
    )
    return "\n".join(lines)
