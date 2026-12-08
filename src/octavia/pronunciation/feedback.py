"""Deterministic feedback texts (no LLM: correct by construction, instant, 0 €).

The variant index picks among a few openers so it doesn't sound like a robot.
"""

from octavia.pronunciation.types import Assessment, Issue

PRAISE = [
    "Nailed it! 🎉",
    "That sounded really natural ✨",
    "Clean! Honestly, very American.",
    "Love it, nothing to fix there 👏",
]
ALMOST = ["Almost!", "Close!", "Pretty good!", "Nice try!"]


def _issue_lines(issue: Issue) -> list[str]:
    c = issue.confusion
    lines = [f'🎯 "{issue.word}" ({c.label}): {c.cue_en}']
    if c.pair:
        lines.append(f'Like in "{c.pair[1]}" (not "{c.pair[0]}").')
    if c.tip_fr:
        lines.append(f"🇫🇷 {c.tip_fr}")
    return lines


def render_feedback(a: Assessment, *, last_try: bool, variant: int = 0) -> str:
    score = f"Score: {round(a.score * 100)} %"
    if a.passed or not a.issues:
        head = PRAISE[variant % len(PRAISE)] if a.passed else ALMOST[variant % len(ALMOST)]
        tail = "" if a.passed else ("\nNext one 👇" if last_try else "\nOne more time?")
        return f"{head} {score}{tail}"
    lines = [f"{ALMOST[variant % len(ALMOST)]} {score}"]
    for issue in a.issues:
        lines.append("")
        lines.extend(_issue_lines(issue))
    lines.append("")
    lines.append("Next one 👇" if last_try else "Listen 👂 and send it again?")
    return "\n".join(lines)


def demo_text(issue: Issue) -> str:
    """What Octavia says slowly: the contrast, then the word."""
    pair = issue.confusion.pair
    if pair:
        return f"{pair[0]}... {pair[1]}. {issue.word}."
    return f"{issue.word}... {issue.word}."


def round_summary(scores: list[float], weak_labels: list[str]) -> str:
    clean = sum(1 for s in scores if s >= 0.8)
    avg = round(100 * sum(scores) / len(scores)) if scores else 0
    out = f"Round done! {clean}/{len(scores)} clean, average {avg} % ✨"
    if weak_labels:
        out += f"\nKeep an eye on: {', '.join(weak_labels)}."
    return out + "\n/pronounce for another round, or just talk to me 😉"
