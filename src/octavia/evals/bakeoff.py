"""Blind bake-off: which model makes the best Octavia?  `uv run octavia-bakeoff <command>`

  ping    one tiny call per candidate (checks keys/ids) + a cache check on Anthropic models
  run     every candidate answers every scenario (same prompt, same context) → outputs.json
  score   blind scoring in the terminal: replies shown as A/B/C…, shuffled per scenario
  reveal  names revealed + scores, cost, latency → docs/evals/<date>-tutor-bakeoff.md

Every call goes through the LLM gateway: it counts against the € caps and is logged in
`llm_calls`. The run also has its own hard cap (BAKEOFF_CAP_EUR).
"""

import argparse
import asyncio
import json
import random
import re
import statistics
import string
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from octavia.bootstrap import build_context, close_context
from octavia.config import Settings
from octavia.context import AppContext
from octavia.llm.errors import BudgetExceeded, LLMError
from octavia.llm.pricing import micros_to_eur
from octavia.llm.types import ChatMessage, ChatRequest
from octavia.logging_setup import setup_logging
from octavia.prompts.loader import load_prompt

SCENARIOS_PATH = Path("evals/tutor_scenarios.toml")
RUNS_DIR = Path("data/evals")
REPORTS_DIR = Path("docs/evals")
CRITERIA = {
    "natural": "Natural, American English",
    "correction": "Subtle, useful correction",
    "persona": "Octavia persona / warmth",
    "length": "Length discipline (2–4 sentences)",
    "french": "French explanation quality",
}


# ------------------------------------------------------------------ pure helpers (tested)
@dataclass(frozen=True)
class Scenario:
    id: str
    french_expected: bool
    focus: str
    turns: tuple[ChatMessage, ...]


def load_scenarios(path: Path = SCENARIOS_PATH) -> list[Scenario]:
    data = tomllib.loads(path.read_text("utf-8"))
    return [
        Scenario(
            id=s["id"],
            french_expected=bool(s.get("french_expected", False)),
            focus=s.get("focus", ""),
            turns=tuple(ChatMessage(t["role"], t["content"]) for t in s["turns"]),
        )
        for s in data["scenario"]
    ]


def anonymize(aliases: list[str], seed: int, scenario_id: str) -> dict[str, str]:
    """letter → alias, shuffled differently for every scenario (deterministic per seed)."""
    rng = random.Random(f"{seed}:{scenario_id}")
    shuffled = sorted(aliases)
    rng.shuffle(shuffled)
    return dict(zip(string.ascii_uppercase, shuffled, strict=False))


def count_sentences(text: str) -> int:
    return max(1, len(re.findall(r"[.!?…]+(?:\s|$)", text)))


def aggregate(outputs: dict[str, Any], scores: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Per model: mean score per criterion, overall mean, favourites, length, latency, cost."""
    stats: dict[str, dict[str, Any]] = {}
    for sid, sc in outputs["scenarios"].items():
        for letter, alias in sc["mapping"].items():
            s = stats.setdefault(
                alias,
                {"crit": {}, "fav": 0, "words": [], "sentences": [], "latency": [], "cost": []},
            )
            r = sc["replies"][alias]
            s["words"].append(len(r["text"].split()))
            s["sentences"].append(count_sentences(r["text"]))
            s["latency"].append(r["latency_ms"])
            s["cost"].append(r["cost_eur_micros"])
            given = scores.get(sid, {})
            for crit, val in given.get("scores", {}).get(letter, {}).items():
                if val is not None:
                    s["crit"].setdefault(crit, []).append(val)
            if given.get("favourite") == letter:
                s["fav"] += 1
    out = {}
    for alias, s in stats.items():
        crit = {c: statistics.mean(v) for c, v in s["crit"].items()}
        mean_cost = statistics.mean(s["cost"]) if s["cost"] else 0
        out[alias] = {
            "criteria": crit,
            "overall": statistics.mean(crit.values()) if crit else None,
            "favourites": s["fav"],
            "mean_words": statistics.mean(s["words"]),
            "mean_sentences": statistics.mean(s["sentences"]),
            "p50_latency_ms": statistics.median(s["latency"]),
            "eur_per_reply": micros_to_eur(round(mean_cost)),
            # 30 replies/day × 30 days, uncached: an upper-ish estimate.
            "eur_per_month": micros_to_eur(round(mean_cost * 30 * 30)),
        }
    return out


def render_report(outputs: dict[str, Any], scores: dict[str, Any]) -> str:
    agg = aggregate(outputs, scores)
    ranked = sorted(agg.items(), key=lambda kv: -(kv[1]["overall"] or 0))
    lines = [
        f"# Tutor bake-off ({outputs['started_at'][:10]})",
        "",
        f"Prompt version `{outputs['prompt_version']}` · git `{outputs['git_sha']}` · "
        f"seed {outputs['seed']} · {len(outputs['scenarios'])} scenarios, scored blind.",
        "",
        "| Model | Overall /5 | "
        + " | ".join(CRITERIA.values())
        + " | ❤️ fav | Words | Sentences | p50 latency | € / reply | € / month* |",
        "|" + "---|" * (len(CRITERIA) + 8),
    ]
    for alias, a in ranked:
        crit = " | ".join(
            f"{a['criteria'][c]:.1f}" if c in a["criteria"] else "–" for c in CRITERIA
        )
        overall = f"{a['overall']:.2f}" if a["overall"] is not None else "–"
        lines.append(
            f"| **{alias}** | {overall} | {crit} | {a['favourites']} | {a['mean_words']:.0f} | "
            f"{a['mean_sentences']:.1f} | {a['p50_latency_ms']:.0f} ms | "
            f"{a['eur_per_reply']:.5f} | {a['eur_per_month']:.2f} |"
        )
    lines += ["", "*30 replies/day × 30 days, without prompt-cache savings.", ""]
    for sid, sc in outputs["scenarios"].items():
        lines += [f"## {sid}", "", f"_Focus: {sc['focus']}_", ""]
        lines += [f"> **{t['role']}:** {t['content']}" for t in sc["turns"]] + [""]
        fav = scores.get(sid, {}).get("favourite")
        for letter, alias in sc["mapping"].items():
            mark = " ❤️" if letter == fav else ""
            lines += [f"**{letter} = {alias}**{mark}", "", sc["replies"][alias]["text"], ""]
        if comment := scores.get(sid, {}).get("comment"):
            lines += [f"_Comment: {comment}_", ""]
    return "\n".join(lines)


# ------------------------------------------------------------------ commands
def _available(ctx: AppContext, aliases: tuple[str, ...]) -> list[str]:
    ok = []
    for alias in aliases:
        spec = ctx.gateway.registry.model(alias)
        if ctx.gateway.has_provider(spec):
            ok.append(alias)
        else:
            print(f"⚠️  skipping {alias}: no API key for provider '{spec.provider}'")
    return ok


async def cmd_ping(ctx: AppContext) -> None:
    hello = ChatRequest("Reply with exactly three words.", (ChatMessage("user", "Say hi!"),), 20)
    persona = load_prompt("tutor_system").text
    for alias in _available(ctx, ctx.gateway.registry.bakeoff_candidates):
        try:
            r = await ctx.gateway.complete(hello, purpose="smoke", model_alias=alias)
            print(
                f"✅ {alias:16} {r.response.model_id:28} {r.response.latency_ms:5} ms  "
                f"→ {r.response.text.strip()[:40]!r}"
            )
            if r.spec.provider == "anthropic":
                req = ChatRequest(persona, (ChatMessage("user", "Hey!"),), 30)
                a = await ctx.gateway.complete(req, purpose="smoke", model_alias=alias)
                b = await ctx.gateway.complete(req, purpose="smoke", model_alias=alias)
                print(
                    f"   cache: 1st write={a.response.usage.cache_write_tokens} "
                    f"read={a.response.usage.cache_read_tokens} · 2nd "
                    f"read={b.response.usage.cache_read_tokens}"
                    + (
                        "  ✅"
                        if b.response.usage.cache_read_tokens
                        else "  ⚠️ no cache hit (prefix below the model's minimum?)"
                    )
                )
        except (LLMError, BudgetExceeded) as exc:
            print(f"❌ {alias:16} {type(exc).__name__}: {str(exc)[:120]}")


def _git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


async def cmd_run(ctx: AppContext, yes: bool, seed: int | None) -> Path | None:
    scenarios = load_scenarios()
    aliases = _available(ctx, ctx.gateway.registry.bakeoff_candidates)
    if len(aliases) < 2:
        print("Need at least 2 candidates with an API key (see config/models.toml and .env).")
        return None
    prompt = load_prompt("tutor_system")
    max_tokens = ctx.settings.tutor_max_tokens
    reqs = {s.id: ChatRequest(prompt.text, s.turns, max_tokens) for s in scenarios}
    worst = sum(
        ctx.gateway.worst_case_eur(reqs[s.id], ctx.gateway.registry.model(a))
        for s in scenarios
        for a in aliases
    )
    cap = round(ctx.settings.bakeoff_cap_eur * 1_000_000)
    print(
        f"{len(scenarios)} scenarios × {len(aliases)} models = "
        f"{len(scenarios) * len(aliases)} calls. Worst case ≈ {micros_to_eur(worst):.3f} € "
        f"(cap {ctx.settings.bakeoff_cap_eur} €)."
    )
    if not yes and (await asyncio.to_thread(input, "Go? [y/N] ")).strip().lower() != "y":
        return None

    seed = seed if seed is not None else random.randrange(1_000_000)
    started = datetime.now(UTC)
    outputs: dict[str, Any] = {
        "started_at": started.isoformat(),
        "seed": seed,
        "prompt_version": prompt.version,
        "git_sha": _git_sha(),
        "scenarios": {},
    }
    spent = 0
    for s in scenarios:
        replies = {}
        for alias in aliases:
            spec = ctx.gateway.registry.model(alias)
            if spent + ctx.gateway.worst_case_eur(reqs[s.id], spec) > cap:
                print("🛑 bake-off cap reached, stopping.")
                break
            try:
                r = await ctx.gateway.complete(
                    reqs[s.id], purpose="bakeoff", model_alias=alias, prompt_version=prompt.version
                )
            except (LLMError, BudgetExceeded) as exc:
                print(f"❌ {s.id} / {alias}: {type(exc).__name__}")
                continue
            spent += r.cost_eur_micros
            replies[alias] = {
                "text": r.response.text.strip(),
                "stop": r.response.stop_reason,
                "latency_ms": r.response.latency_ms,
                "cost_eur_micros": r.cost_eur_micros,
                "usage": r.response.usage.__dict__,
            }
            print(f"  ✓ {s.id:18} {alias}")
        outputs["scenarios"][s.id] = {
            "focus": s.focus,
            "french_expected": s.french_expected,
            "turns": [{"role": t.role, "content": t.content} for t in s.turns],
            "replies": replies,
            "mapping": anonymize(list(replies), seed, s.id),
        }

    run_dir = RUNS_DIR / started.strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "outputs.json").write_text(json.dumps(outputs, ensure_ascii=False, indent=2))
    print(
        f"\nDone: {micros_to_eur(spent):.4f} € spent. Now score blind:\n"
        f"  uv run octavia-bakeoff score {run_dir.name}"
    )
    return run_dir


def _ask_int(label: str) -> int | None:
    while True:
        raw = input(f"    {label} [1-5, Enter=skip]: ").strip()
        if not raw:
            return None
        if raw.isdigit() and 1 <= int(raw) <= 5:
            return int(raw)


def cmd_score(run_dir: Path) -> None:
    outputs = json.loads((run_dir / "outputs.json").read_text())
    scores_path = run_dir / "scores.json"
    scores = json.loads(scores_path.read_text()) if scores_path.exists() else {}
    for sid, sc in outputs["scenarios"].items():
        if sid in scores:
            continue
        print("\n" + "=" * 70 + f"\nScenario: {sid}\n" + "=" * 70)
        for t in sc["turns"]:
            print(f"  {t['role']:>9}: {t['content']}")
        entry: dict[str, Any] = {"scores": {}}
        for letter, alias in sc["mapping"].items():
            print(f"\n--- Reply {letter} ---\n{sc['replies'][alias]['text']}\n")
            crits = {
                c: _ask_int(label)
                for c, label in CRITERIA.items()
                if c != "french" or sc["french_expected"]
            }
            entry["scores"][letter] = crits
        letters = "/".join(sc["mapping"])
        entry["favourite"] = input(f"\n  ❤️ Favourite ({letters}): ").strip().upper() or None
        entry["comment"] = input("  Comment (optional): ").strip()
        scores[sid] = entry
        scores_path.write_text(json.dumps(scores, ensure_ascii=False, indent=2))
    print(f"\nAll scored. Reveal with: uv run octavia-bakeoff reveal {run_dir.name}")


def cmd_reveal(run_dir: Path) -> None:
    outputs = json.loads((run_dir / "outputs.json").read_text())
    scores_path = run_dir / "scores.json"
    scores = json.loads(scores_path.read_text()) if scores_path.exists() else {}
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"{outputs['started_at'][:10]}-tutor-bakeoff.md"
    path.write_text(render_report(outputs, scores) + "\n")
    print(render_report(outputs, scores).split("\n## ")[0])
    print(f"\nFull report: {path}")


async def _with_ctx(fn: str, args: argparse.Namespace) -> None:
    ctx = await build_context(Settings())  # type: ignore[call-arg]
    try:
        if fn == "ping":
            await cmd_ping(ctx)
        else:
            await cmd_run(ctx, args.yes, args.seed)
    finally:
        await close_context(ctx)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="octavia-bakeoff",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ping")
    run = sub.add_parser("run")
    run.add_argument("--yes", action="store_true")
    run.add_argument("--seed", type=int)
    for name in ("score", "reveal"):
        sub.add_parser(name).add_argument("run", help="run folder name under data/evals/")
    args = parser.parse_args()
    setup_logging("WARNING", "console")
    if args.cmd in ("ping", "run"):
        asyncio.run(_with_ctx(args.cmd, args))
    else:
        run_dir = RUNS_DIR / args.run
        if not (run_dir / "outputs.json").exists():
            sys.exit(f"No run at {run_dir}")
        (cmd_score if args.cmd == "score" else cmd_reveal)(run_dir)
