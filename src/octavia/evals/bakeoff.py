"""Blind bake-off: which model (or which prompt) makes the best Octavia?
`uv run octavia-bakeoff <command>`

  ping    one tiny call per candidate (checks keys/ids) + a cache check on Anthropic models
  run     every candidate answers every scenario (same context) → outputs.json
            default: model candidates from config/models.toml, one prompt
            --prompts v1,current [--model haiku55]: prompt A/B on ONE model
  score   blind scoring in the terminal: replies shown as A/B/C…, shuffled per scenario
  reveal  names + scores, automatic checks, cost, latency → docs/evals/<date>-tutor-<kind>.md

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
from importlib import resources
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
PROMPT_BASE = "tutor_system"
TIP_MARK = "💡"
CRITERIA = {
    "natural": "Natural, American English",
    "correction": "Subtle, useful correction",
    "persona": "Octavia persona / warmth",
    "length": "Length discipline (2–4 sentences)",
    "french": "French explanation quality",
}
# Heuristic: phrases that point out a mistake in the BODY of the reply (it should only recast).
BODY_CORRECTION_RE = re.compile(
    r"would say|you'?d say|we say|people say|is what (most )?\w+ (would )?say|instead of|"
    r"you mean|the right (word|way|form)|\bcorrect(ion)?\b|should be|small thing|quick tip|"
    r"by the way, it'?s",
    re.IGNORECASE,
)
QUOTED_RE = re.compile(r"[\"“](.+?)[\"”]")


# ------------------------------------------------------------------ pure helpers (tested)
@dataclass(frozen=True)
class Scenario:
    id: str
    french_expected: bool
    focus: str
    turns: tuple[ChatMessage, ...]
    tip: str = "optional"  # "optional" | "never" (no 💡 expected: no real mistake)
    body_correction_ok: bool = False  # True when the user asked for feedback / an explanation


@dataclass(frozen=True)
class Candidate:
    label: str  # what the report shows, e.g. "haiku55" or "haiku55@v1"
    model_alias: str
    prompt_name: str


def load_scenarios(path: Path = SCENARIOS_PATH) -> list[Scenario]:
    data = tomllib.loads(path.read_text("utf-8"))
    out = []
    for s in data["scenario"]:
        tip = s.get("tip", "optional")
        if tip not in ("optional", "never"):
            raise ValueError(f"scenario {s['id']!r}: tip must be 'optional' or 'never'")
        out.append(
            Scenario(
                id=s["id"],
                french_expected=bool(s.get("french_expected", False)),
                focus=s.get("focus", ""),
                turns=tuple(ChatMessage(t["role"], t["content"]) for t in s["turns"]),
                tip=tip,
                body_correction_ok=bool(s.get("body_correction_ok", False)),
            )
        )
    return out


def prompt_name_for(variant: str) -> str:
    """'current' → tutor_system (production prompt), 'v1' → tutor_system_v1 (frozen copy)."""
    return PROMPT_BASE if variant == "current" else f"{PROMPT_BASE}_{variant}"


def parse_prompt_variants(spec: str, model: str) -> list[Candidate]:
    variants = [v.strip() for v in spec.split(",") if v.strip()]
    if len(variants) < 2 or len(set(variants)) != len(variants):
        raise ValueError("--prompts needs at least 2 distinct variants, e.g. v1,current")
    prompts_dir = resources.files("octavia.prompts")
    for v in variants:
        if not (prompts_dir / f"{prompt_name_for(v)}.md").is_file():
            raise ValueError(f"unknown prompt variant {v!r}: no {prompt_name_for(v)}.md")
    return [Candidate(f"{model}@{v}", model, prompt_name_for(v)) for v in variants]


def anonymize(aliases: list[str], seed: int, scenario_id: str) -> dict[str, str]:
    """letter → candidate label, shuffled differently for every scenario (deterministic)."""
    rng = random.Random(f"{seed}:{scenario_id}")
    shuffled = sorted(aliases)
    rng.shuffle(shuffled)
    return dict(zip(string.ascii_uppercase, shuffled, strict=False))


def count_sentences(text: str) -> int:
    return max(1, len(re.findall(r"[.!?…]+(?:\s|$)", text)))


def split_tip(text: str) -> tuple[str, str | None]:
    """(body, tip line) — the tip is everything from the first 💡 on."""
    i = text.find(TIP_MARK)
    if i < 0:
        return text.strip(), None
    return text[:i].strip(), text[i:].strip()


def reply_checks(text: str) -> dict[str, Any]:
    """Cheap, objective-ish measures of one reply (heuristics, not judgments)."""
    body, tip = split_tip(text)
    why_words = 0
    if tip:
        m = QUOTED_RE.search(tip)
        why = tip[m.end() :] if m else ""
        why_words = len(why.split())
    return {
        "body_sentences": count_sentences(body) if body else 0,
        "questions": body.count("?"),
        "paragraphs": len([p for p in re.split(r"\n\s*\n", body) if p.strip()]),
        "has_tip": tip is not None,
        "tip_why_words": why_words,
        "body_flags_correction": bool(BODY_CORRECTION_RE.search(body)),
    }


def _pct(values: list[bool]) -> float | None:
    return 100 * sum(values) / len(values) if values else None


def aggregate(outputs: dict[str, Any], scores: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Per candidate: scores per criterion, overall, favourites, automatic checks, cost."""
    stats: dict[str, dict[str, Any]] = {}
    for sid, sc in outputs["scenarios"].items():
        tip_policy = sc.get("tip", "optional")
        body_ok = sc.get("body_correction_ok", False)
        for letter, label in sc["mapping"].items():
            s = stats.setdefault(
                label,
                {
                    "crit": {},
                    "fav": 0,
                    "words": [],
                    "sentences": [],
                    "latency": [],
                    "cost": [],
                    "checks": [],
                    "flags": [],
                    "unwanted": 0,
                },
            )
            r = sc["replies"][label]
            s["words"].append(len(r["text"].split()))
            s["sentences"].append(count_sentences(r["text"]))
            s["latency"].append(r["latency_ms"])
            s["cost"].append(r["cost_eur_micros"])
            ck = reply_checks(r["text"])
            s["checks"].append(ck)
            if not body_ok:
                s["flags"].append(ck["body_flags_correction"])
            if tip_policy == "never" and ck["has_tip"]:
                s["unwanted"] += 1
            given = scores.get(sid, {})
            for crit, val in given.get("scores", {}).get(letter, {}).items():
                if val is not None:
                    s["crit"].setdefault(crit, []).append(val)
            if given.get("favourite") == letter:
                s["fav"] += 1
    out = {}
    for label, s in stats.items():
        crit = {c: statistics.mean(v) for c, v in s["crit"].items()}
        mean_cost = statistics.mean(s["cost"]) if s["cost"] else 0
        checks = s["checks"]
        whys = [c["tip_why_words"] for c in checks if c["has_tip"]]
        out[label] = {
            "criteria": crit,
            "overall": statistics.mean(crit.values()) if crit else None,
            "favourites": s["fav"],
            "mean_words": statistics.mean(s["words"]),
            "mean_sentences": statistics.mean(s["sentences"]),
            "mean_body_sentences": statistics.mean(c["body_sentences"] for c in checks),
            "tip_rate": _pct([c["has_tip"] for c in checks]),
            "tip_unwanted": s["unwanted"],
            "multi_q_rate": _pct([c["questions"] > 1 for c in checks]),
            "multi_para_rate": _pct([c["paragraphs"] > 1 for c in checks]),
            "body_flag_rate": _pct(s["flags"]),
            "mean_tip_why_words": statistics.mean(whys) if whys else None,
            "p50_latency_ms": statistics.median(s["latency"]),
            "eur_per_reply": micros_to_eur(round(mean_cost)),
            # 30 replies/day × 30 days, uncached: an upper-ish estimate.
            "eur_per_month": micros_to_eur(round(mean_cost * 30 * 30)),
        }
    return out


def _f(v: float | None, fmt: str) -> str:
    return "–" if v is None else format(v, fmt)


def render_report(outputs: dict[str, Any], scores: dict[str, Any], run_name: str = "") -> str:
    agg = aggregate(outputs, scores)
    ranked = sorted(agg.items(), key=lambda kv: -(kv[1]["overall"] or 0))
    kind = outputs.get("kind", "bakeoff")
    title = "Tutor prompt A/B" if kind == "prompt_ab" else "Tutor bake-off"
    if versions := outputs.get("prompt_versions"):
        prompts = ", ".join(f"`{label}` = `{v}`" for label, v in versions.items())
    else:
        prompts = f"Prompt version `{outputs['prompt_version']}`"
    run = f" · run `{run_name}`" if run_name else ""
    lines = [
        f"# {title} ({outputs['started_at'][:10]})",
        "",
        f"{prompts} · git `{outputs['git_sha']}` · seed {outputs['seed']}{run} · "
        f"{len(outputs['scenarios'])} scenarios, scored blind.",
        "",
        "| Candidate | Overall /5 | "
        + " | ".join(CRITERIA.values())
        + " | ❤️ fav | Words | Sentences | p50 latency | € / reply | € / month* |",
        "|" + "---|" * (len(CRITERIA) + 8),
    ]
    for label, a in ranked:
        crit = " | ".join(_f(a["criteria"].get(c), ".1f") for c in CRITERIA)
        lines.append(
            f"| **{label}** | {_f(a['overall'], '.2f')} | {crit} | {a['favourites']} | "
            f"{a['mean_words']:.0f} | {a['mean_sentences']:.1f} | {a['p50_latency_ms']:.0f} ms | "
            f"{a['eur_per_reply']:.5f} | {a['eur_per_month']:.2f} |"
        )
    lines += [
        "",
        "*30 replies/day × 30 days, without prompt-cache savings.",
        "",
        "**Automatic checks (heuristics).** Body = the reply without the 💡 line.",
        "",
        "| Candidate | Body sentences | 💡 rate | 💡 when no mistake | >1 question | "
        ">1 paragraph | Body points out a mistake | 💡 why (words) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for label, a in ranked:
        lines.append(
            f"| **{label}** | {a['mean_body_sentences']:.1f} | {_f(a['tip_rate'], '.0f')} % | "
            f"{a['tip_unwanted']} | {_f(a['multi_q_rate'], '.0f')} % | "
            f"{_f(a['multi_para_rate'], '.0f')} % | {_f(a['body_flag_rate'], '.0f')} % | "
            f"{_f(a['mean_tip_why_words'], '.1f')} |"
        )
    lines.append("")
    for sid, sc in outputs["scenarios"].items():
        lines += [f"## {sid}", "", f"_Focus: {sc['focus']}_", ""]
        lines += [f"> **{t['role']}:** {t['content']}" for t in sc["turns"]] + [""]
        fav = scores.get(sid, {}).get("favourite")
        for letter, label in sc["mapping"].items():
            mark = " ❤️" if letter == fav else ""
            lines += [f"**{letter} = {label}**{mark}", "", sc["replies"][label]["text"], ""]
        if comment := scores.get(sid, {}).get("comment"):
            lines += [f"_Comment: {comment}_", ""]
    return "\n".join(lines)


def report_path(outputs: dict[str, Any], run_name: str, reports_dir: Path = REPORTS_DIR) -> Path:
    """One report per run: never overwrite the report of ANOTHER run (ADRs link to them)."""
    kind = outputs.get("kind", "bakeoff")
    path = reports_dir / f"{outputs['started_at'][:10]}-tutor-{kind}.md"
    if path.exists() and f"`{run_name}`" not in path.read_text("utf-8"):
        path = reports_dir / f"{run_name}-tutor-{kind}.md"
    return path


# ------------------------------------------------------------------ commands
def _available(ctx: AppContext, aliases: tuple[str, ...] | list[str]) -> list[str]:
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
    persona = load_prompt(PROMPT_BASE).text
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


def _candidates(ctx: AppContext, model: str | None, prompts: str | None) -> list[Candidate]:
    if prompts:
        alias = model or ctx.gateway.registry.roles["tutor"]
        if not _available(ctx, [alias]):
            return []
        return parse_prompt_variants(prompts, alias)
    aliases = _available(ctx, ctx.gateway.registry.bakeoff_candidates)
    return [Candidate(a, a, PROMPT_BASE) for a in aliases]


async def cmd_run(
    ctx: AppContext,
    yes: bool,
    seed: int | None,
    *,
    model: str | None = None,
    prompts: str | None = None,
) -> Path | None:
    scenarios = load_scenarios()
    candidates = _candidates(ctx, model, prompts)
    if len(candidates) < 2:
        print("Need at least 2 candidates with an API key (see config/models.toml and .env).")
        return None
    kind = "prompt_ab" if prompts else "bakeoff"
    loaded = {c.label: load_prompt(c.prompt_name) for c in candidates}
    max_tokens = ctx.settings.tutor_max_tokens
    reqs = {
        (s.id, c.label): ChatRequest(loaded[c.label].text, s.turns, max_tokens)
        for s in scenarios
        for c in candidates
    }
    specs = {c.label: ctx.gateway.registry.model(c.model_alias) for c in candidates}
    worst = sum(ctx.gateway.worst_case_eur(reqs[k], specs[k[1]]) for k in reqs)
    cap = round(ctx.settings.bakeoff_cap_eur * 1_000_000)
    print(
        f"{len(scenarios)} scenarios × {len(candidates)} candidates = {len(reqs)} calls. "
        f"Worst case ≈ {micros_to_eur(worst):.3f} € (cap {ctx.settings.bakeoff_cap_eur} €)."
    )
    if not yes and (await asyncio.to_thread(input, "Go? [y/N] ")).strip().lower() != "y":
        return None

    seed = seed if seed is not None else random.randrange(1_000_000)
    started = datetime.now(UTC)
    outputs: dict[str, Any] = {
        "kind": kind,
        "started_at": started.isoformat(),
        "seed": seed,
        "prompt_versions": {label: p.version for label, p in loaded.items()},
        "git_sha": _git_sha(),
        "scenarios": {},
    }
    if kind == "bakeoff":
        outputs["prompt_version"] = load_prompt(PROMPT_BASE).version
    spent = 0
    for s in scenarios:
        replies = {}
        for c in candidates:
            req = reqs[(s.id, c.label)]
            if spent + ctx.gateway.worst_case_eur(req, specs[c.label]) > cap:
                print("🛑 bake-off cap reached, stopping.")
                break
            try:
                r = await ctx.gateway.complete(
                    req,
                    purpose="bakeoff",
                    model_alias=c.model_alias,
                    prompt_version=loaded[c.label].version,
                )
            except (LLMError, BudgetExceeded) as exc:
                print(f"❌ {s.id} / {c.label}: {type(exc).__name__}")
                continue
            spent += r.cost_eur_micros
            replies[c.label] = {
                "text": r.response.text.strip(),
                "stop": r.response.stop_reason,
                "latency_ms": r.response.latency_ms,
                "cost_eur_micros": r.cost_eur_micros,
                "usage": r.response.usage.__dict__,
            }
            print(f"  ✓ {s.id:18} {c.label}")
        outputs["scenarios"][s.id] = {
            "focus": s.focus,
            "french_expected": s.french_expected,
            "tip": s.tip,
            "body_correction_ok": s.body_correction_ok,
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
        for letter, label in sc["mapping"].items():
            print(f"\n--- Reply {letter} ---\n{sc['replies'][label]['text']}\n")
            crits = {
                c: _ask_int(name)
                for c, name in CRITERIA.items()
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
    report = render_report(outputs, scores, run_dir.name)
    path = report_path(outputs, run_dir.name)
    path.write_text(report + "\n")
    print(report.split("\n## ")[0])
    print(f"\nFull report: {path}")


async def _with_ctx(fn: str, args: argparse.Namespace) -> None:
    ctx = await build_context(Settings())  # type: ignore[call-arg]
    try:
        if fn == "ping":
            await cmd_ping(ctx)
        else:
            await cmd_run(ctx, args.yes, args.seed, model=args.model, prompts=args.prompts)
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
    run.add_argument("--prompts", help="prompt A/B, e.g. v1,current (current = tutor_system.md)")
    run.add_argument("--model", help="model alias for --prompts (default: the tutor role)")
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
