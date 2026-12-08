"""The end-of-session analyst: builds its request and validates its JSON output (ADR-016).

Output contract: "JSON only" prompting → local parsing → item-by-item pydantic validation →
business checks. A bad ITEM is dropped and counted (it never costs a new call); only an
unusable OUTPUT (not JSON, wrong shape, cut off) triggers the single repair call.

Anti-hallucination: every quoted excerpt must really appear (after normalisation) in a message
of the right speaker: learner for errors and reuses, Octavia for introduced expressions.
"""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from octavia.core.tokens import PER_MESSAGE_OVERHEAD, estimate_tokens
from octavia.llm.types import ChatMessage, ChatRequest
from octavia.prompts.loader import Prompt, load_prompt

Category = Literal[
    "calque",
    "false_friend",
    "basic_vocabulary",
    "collocation",
    "phrasal_idiom",
    "tense",
    "preposition",
    "article",
    "naturalness",
]
CAPS = {"errors": 25, "expressions_introduced": 8, "expressions_reused": 20, "facts": 10}
MAX_SAME_ERROR = 3
FOLLOW_UP_HORIZON_DAYS = 180
BAD_OUTPUT_CAP = 4000

_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "«": '"', "»": '"'})
_EDGE_PUNCT = " \t\n.,!?;:\"'()…-"


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES).casefold()
    return re.sub(r"\s+", " ", text).strip(_EDGE_PUNCT)


# ------------------------------------------------------------------ input side
@dataclass(frozen=True)
class SourceMessage:
    id: int  # messages.id
    role: str  # "user" | "assistant"
    content: str
    created_at: str


@dataclass(frozen=True)
class IndexedMessage:
    ref: str  # "L3" / "O2"
    msg: SourceMessage
    norm: str


@dataclass
class TranscriptIndex:
    by_ref: dict[str, IndexedMessage] = field(default_factory=dict)

    def find(self, excerpt: str, ref: str, prefix: str) -> IndexedMessage | None:
        """The message containing `excerpt`: the cited one first, else any of that speaker."""
        needle = normalize(excerpt)
        if not needle:
            return None
        cited = self.by_ref.get(ref)
        if cited and ref.startswith(prefix) and needle in cited.norm:
            return cited
        for m in self.by_ref.values():
            if m.ref.startswith(prefix) and needle in m.norm:
                return m
        return None


@dataclass(frozen=True)
class KnownFact:
    id: int
    fact: str


@dataclass(frozen=True)
class TrackedExpression:
    id: int
    expression: str


def analyst_prompt() -> Prompt:
    return load_prompt("analyst_system")


def build_analyst_request(
    messages: list[SourceMessage],
    facts: list[KnownFact],
    expressions: list[TrackedExpression],
    session_date: date,
    *,
    max_tokens: int,
    transcript_budget_tokens: int,
    timeout_s: float | None = None,
    prompt: Prompt | None = None,
) -> tuple[ChatRequest, TranscriptIndex, bool]:
    """(request, index of ALL messages, transcript truncated?). Refs are numbered per speaker
    over the whole session, so they stay stable when the oldest lines are dropped."""
    index = TranscriptIndex()
    lines: list[str] = []
    counters = {"user": 0, "assistant": 0}
    for m in messages:
        counters[m.role] += 1
        prefix = "L" if m.role == "user" else "O"
        ref = f"{prefix}{counters[m.role]}"
        index.by_ref[ref] = IndexedMessage(ref, m, normalize(m.content))
        speaker = "LEARNER" if m.role == "user" else "OCTAVIA"
        lines.append(f"[{ref}] {speaker}: {m.content}")

    kept: list[str] = []
    used = 0
    for line in reversed(lines):  # newest first, within the budget
        cost = estimate_tokens(line) + PER_MESSAGE_OVERHEAD
        if kept and used + cost > transcript_budget_tokens:
            break
        kept.append(line)
        used += cost
    kept.reverse()
    truncated = len(kept) < len(lines)
    if truncated:
        kept.insert(0, f"[... {len(lines) - len(kept)} earlier messages omitted ...]")

    known = "\n".join(f"  [{f.id}] {f.fact}" for f in facts) or "  (none)"
    tracked = "\n".join(f"  [{e.id}] {e.expression}" for e in expressions) or "  (none)"
    user = (
        "<context>\n"
        f"session_date: {session_date.isoformat()} ({session_date.strftime('%A')})\n"
        f"known_facts:\n{known}\n"
        f"tracked_expressions:\n{tracked}\n"
        "</context>\n<transcript>\n" + "\n".join(kept) + "\n</transcript>\n"
        "Return the JSON object now."
    )
    prompt = prompt or analyst_prompt()
    req = ChatRequest(
        system_stable=prompt.text,
        messages=(ChatMessage("user", user),),
        max_tokens=max_tokens,
        timeout_s=timeout_s,
    )
    return req, index, truncated


def build_repair_request(req: ChatRequest, bad_output: str, problem: str) -> ChatRequest:
    """One second chance: show the model its own output and what was wrong with it."""
    return ChatRequest(
        system_stable=req.system_stable,
        messages=(
            *req.messages,
            ChatMessage("assistant", bad_output[:BAD_OUTPUT_CAP] or "(empty)"),
            ChatMessage(
                "user",
                f"Your previous reply was not valid: {problem[:300]}. Reply again with ONLY the "
                "corrected JSON object, exactly following the schema. If you were cut off, "
                "report fewer items.",
            ),
        ),
        max_tokens=req.max_tokens,
        timeout_s=req.timeout_s,
    )


# ------------------------------------------------------------------ output side
class _ErrorItem(BaseModel):
    msg: str = Field(pattern=r"^L\d+$")
    category: Category
    original: str = Field(min_length=1, max_length=200)
    corrected: str = Field(min_length=1, max_length=200)
    explanation_fr: str = Field(min_length=1, max_length=300)


class _IntroducedItem(BaseModel):
    msg: str = Field(pattern=r"^O\d+$")
    expression: str = Field(min_length=2, max_length=80)
    excerpt: str = Field(min_length=2, max_length=200)
    meaning_fr: str = Field(min_length=1, max_length=200)


class _ReusedItem(BaseModel):
    id: int
    msg: str = Field(pattern=r"^L\d+$")
    excerpt: str = Field(min_length=2, max_length=200)


class _FactItem(BaseModel):
    op: Literal["new", "update", "retire"]
    id: int | None = None
    fact: str | None = Field(default=None, min_length=3, max_length=200)
    follow_up_on: str | None = None

    @model_validator(mode="after")
    def _shape(self) -> "_FactItem":
        if self.op == "new" and (self.id is not None or not self.fact):
            raise ValueError("new: needs a fact and no id")
        if self.op == "update" and (self.id is None or not self.fact):
            raise ValueError("update: needs an id and a fact")
        if self.op == "retire" and self.id is None:
            raise ValueError("retire: needs an id")
        return self


@dataclass(frozen=True)
class ErrorRec:
    message_id: int
    category: str
    original: str
    corrected: str
    explanation_fr: str
    occurred_at: str


@dataclass(frozen=True)
class IntroducedRec:
    message_id: int
    expression: str
    norm: str
    excerpt: str
    meaning_fr: str
    used_at: str


@dataclass(frozen=True)
class ReusedRec:
    expression_id: int
    message_id: int
    excerpt: str
    used_at: str


@dataclass(frozen=True)
class FactRec:
    op: str
    id: int | None
    fact: str | None
    follow_up_on: str | None


@dataclass
class AnalystResult:
    errors: list[ErrorRec] = field(default_factory=list)
    introduced: list[IntroducedRec] = field(default_factory=list)
    reused: list[ReusedRec] = field(default_factory=list)
    facts: list[FactRec] = field(default_factory=list)
    dropped: dict[str, int] = field(default_factory=dict)  # reason → count (no content)

    @property
    def kept(self) -> int:
        return len(self.errors) + len(self.introduced) + len(self.reused) + len(self.facts)

    @property
    def dropped_total(self) -> int:
        return sum(self.dropped.values())

    def drop(self, reason: str) -> None:
        self.dropped[reason] = self.dropped.get(reason, 0) + 1


class AnalystOutputError(Exception):
    """The output as a whole is unusable (not JSON, wrong shape): worth one repair call."""


def expression_key(expression: str) -> str:
    return re.sub(r"\s+", " ", expression.casefold()).strip()


def _load_json(text: str) -> dict:
    t = re.sub(r"^\s*```(?:json)?|```\s*$", "", text.strip())
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        raise AnalystOutputError("no JSON object found")
    try:
        data = json.loads(t[start : end + 1])
    except json.JSONDecodeError as exc:
        raise AnalystOutputError(f"invalid JSON ({exc.msg} at char {exc.pos})") from exc
    if not isinstance(data, dict):
        raise AnalystOutputError("the top level must be a JSON object")
    for key in CAPS:
        if key in data and not isinstance(data[key], list):
            raise AnalystOutputError(f'"{key}" must be a list')
    return data


def _follow_up(value: str | None, session_date: date) -> str | None:
    if not value:
        return None
    try:
        d = date.fromisoformat(value)
    except ValueError:
        return None
    ok = session_date <= d <= session_date + timedelta(days=FOLLOW_UP_HORIZON_DAYS)
    return d.isoformat() if ok else None


def parse_output(
    text: str,
    index: TranscriptIndex,
    *,
    known_fact_ids: set[int],
    tracked_expression_ids: set[int],
    session_date: date,
) -> AnalystResult:
    data = _load_json(text)
    out = AnalystResult()
    items = {k: list(data.get(k) or [])[:cap] for k, cap in CAPS.items()}
    for k, cap in CAPS.items():
        extra = len(data.get(k) or []) - cap
        if extra > 0:
            out.dropped["over_cap"] = out.dropped.get("over_cap", 0) + extra

    seen: dict[tuple[str, str], int] = {}
    for raw in items["errors"]:
        try:
            e = _ErrorItem.model_validate(raw)
        except ValidationError:
            out.drop("error_schema")
            continue
        if normalize(e.original) == normalize(e.corrected):
            out.drop("error_unchanged")
            continue
        hit = index.find(e.original, e.msg, "L")
        if hit is None:
            out.drop("error_excerpt_not_found")
            continue
        key = (e.category, normalize(e.original))
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > MAX_SAME_ERROR:
            out.drop("error_duplicate")
            continue
        out.errors.append(
            ErrorRec(
                hit.msg.id,
                e.category,
                e.original,
                e.corrected,
                e.explanation_fr,
                hit.msg.created_at,
            )
        )

    intro_keys: set[str] = set()
    for raw in items["expressions_introduced"]:
        try:
            x = _IntroducedItem.model_validate(raw)
        except ValidationError:
            out.drop("expression_schema")
            continue
        hit = index.find(x.excerpt, x.msg, "O")
        key = expression_key(x.expression)
        if hit is None:
            out.drop("expression_excerpt_not_found")
            continue
        if key in intro_keys:
            out.drop("expression_duplicate")
            continue
        intro_keys.add(key)
        out.introduced.append(
            IntroducedRec(
                hit.msg.id, x.expression.strip(), key, x.excerpt, x.meaning_fr, hit.msg.created_at
            )
        )

    reused_ids: set[int] = set()
    for raw in items["expressions_reused"]:
        try:
            r = _ReusedItem.model_validate(raw)
        except ValidationError:
            out.drop("reuse_schema")
            continue
        if r.id not in tracked_expression_ids:
            out.drop("reuse_unknown_id")
            continue
        hit = index.find(r.excerpt, r.msg, "L")
        if hit is None:
            out.drop("reuse_excerpt_not_found")
            continue
        if r.id in reused_ids:
            continue
        reused_ids.add(r.id)
        out.reused.append(ReusedRec(r.id, hit.msg.id, r.excerpt, hit.msg.created_at))

    for raw in items["facts"]:
        try:
            f = _FactItem.model_validate(raw)
        except ValidationError:
            out.drop("fact_schema")
            continue
        if f.op != "new" and f.id not in known_fact_ids:
            out.drop("fact_unknown_id")
            continue
        out.facts.append(
            FactRec(
                f.op,
                f.id,
                f.fact.strip() if f.fact else None,
                _follow_up(f.follow_up_on, session_date),
            )
        )
    return out
