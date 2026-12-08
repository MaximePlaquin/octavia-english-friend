"""From an alignment to an assessment: score, checks per tracked sound, issues to report.

False positives are the main enemy (a coach that wrongly says "I heard sink" loses trust):
- only known French-speaker confusions are reported (confusions.toml), anything else only
  lowers the score;
- vowel confusions only on stressed vowels;
- nothing reported on a word that was skipped (most of its phones missing): a skipped word
  is not a mispronounced one. (Whisper is NOT used for this: when you say "sink", Whisper
  writes "sink", which is exactly the error we want to catch.)
- nothing reported when the model itself is unsure of what it heard (low confidence);
- at most `max_issues`, one per sound, the sentence's target sounds first.
"""

import re

from octavia.pronunciation.phones import is_vowel
from octavia.pronunciation.types import (
    AlignOp,
    Assessment,
    Confusion,
    Expected,
    HeardPhone,
    Issue,
    SoundCheck,
    SoundKey,
)

_FUNCTION = (
    "a an the and or but of to in on at for with from by as is are was were be been am "
    "i you he she it we they me him her us them my your his its our their this that "
    "do does did have has had will would can could should not no so if than then"
)
FUNCTION_WORDS = frozenset(_FUNCTION.split())
_EXTRA_ED_VOWELS = frozenset({"IH", "IX", "AX", "EH", "IY", "IY_U"})


def normalize_word(w: str) -> str:
    return re.sub(r"[^a-z]", "", w.lower())


def assess(
    expected: Expected,
    heard: tuple[HeardPhone, ...],
    ops: list[AlignOp],
    confusions: dict[SoundKey, Confusion],
    *,
    targets: tuple[SoundKey, ...] = (),
    heard_words: set[str] | None = None,
    max_issues: int = 2,
    pass_score: float = 0.8,
    min_confidence: float = 0.5,
) -> Assessment:
    exp = expected.phones
    words = expected.words
    by_exp: dict[int, AlignOp] = {op.exp: op for op in ops if op.exp is not None}
    ins_after: dict[int, list[HeardPhone]] = {}
    for op in ops:
        if op.kind == "ins" and op.heard is not None:
            ins_after.setdefault(op.after, []).append(heard[op.heard])

    def heard_at(i: int) -> HeardPhone | None:
        op = by_exp.get(i)
        return heard[op.heard] if op and op.heard is not None else None

    deleted: dict[int, int] = {}
    total: dict[int, int] = {}
    for i, p in enumerate(exp):
        total[p.word_index] = total.get(p.word_index, 0) + 1
        if (op := by_exp.get(i)) is not None and op.kind == "del":
            deleted[p.word_index] = deleted.get(p.word_index, 0) + 1

    def word_ok(wi: int) -> bool:  # the word was actually said (not skipped)
        if 2 * deleted.get(wi, 0) > total[wi]:
            return False
        return heard_words is None or normalize_word(words[wi]) in heard_words

    found: list[tuple[SoundCheck, Confusion, int, bool]] = []  # check, confusion, pos, credible

    def add(sound: SoundKey, i: int, ok: bool, h: HeardPhone | None) -> None:
        c = confusions.get(sound)
        if c is None:
            return
        word = words[exp[i].word_index]
        if normalize_word(word) in c.ignore_words:
            return
        credible = word_ok(exp[i].word_index) and (h is None or h.prob >= min_confidence)
        if not ok and not credible:
            return  # unsure: neither reported nor recorded as a miss
        found.append((SoundCheck(sound, word, ok, h.symbol if h else None), c, i, credible))

    # 1. Substitution confusions (θ→s, ɪ→iː…).
    for c in confusions.values():
        if c.kind != "sub":
            continue
        for i, p in enumerate(exp):
            if p.cls in c.expected and (p.stressed or not c.stressed_only):
                op, h = by_exp.get(i), heard_at(i)
                wrong = op is not None and op.kind == "sub" and h is not None and h.cls in c.wrong
                add(c.key, i, not wrong, h)

    # 2. Rules.
    first_of_word = {p.word_index: i for i, p in reversed(list(enumerate(exp)))}
    last_of_word = {p.word_index: i for i, p in enumerate(exp)}
    for wi, first in first_of_word.items():
        p = exp[first]
        if p.cls == "H":
            op = by_exp.get(first)
            add("h_dropped", first, not (op and op.kind == "del"), None)
        elif is_vowel(p.cls) and normalize_word(words[wi]) not in FUNCTION_WORDS:
            extra = [h for h in ins_after.get(first - 1, []) if h.cls == "H"]
            add("h_added", first, not extra, extra[0] if extra else None)
    for wi, last in last_of_word.items():
        w = normalize_word(words[wi])
        p = exp[last]
        if (
            w.endswith("ed")
            and p.cls in ("T", "D")
            and last > 0
            and exp[last - 1].word_index == wi
            and not is_vowel(exp[last - 1].cls)
        ):
            extra = [h for h in ins_after.get(last - 1, []) if h.cls in _EXTRA_ED_VOWELS]
            add("ed_extra", last, not extra, extra[0] if extra else None)
        elif (
            not is_vowel(p.cls)
            and len(w) >= 3
            and w not in FUNCTION_WORDS
            and not (last + 1 < len(exp) and exp[last + 1].cls == p.cls)  # linking: "bad day"
        ):
            op = by_exp.get(last)
            add("final_cons", last, not (op and op.kind == "del"), None)
    for i, p in enumerate(exp):
        if p.cls == "NG":
            op, h = by_exp.get(i), heard_at(i)
            extra_g = [x for x in ins_after.get(i, []) if x.cls == "G"]
            bad = (op is not None and op.kind == "sub" and h is not None and h.cls == "N") or bool(
                extra_g
            )
            add("ng", i, not bad, h or (extra_g[0] if extra_g else None))

    # 3. Score: share of expected phones said acceptably (inner insertions count half).
    errors = sum(1.0 for op in ops if op.kind in ("sub", "del"))
    errors += sum(0.5 for op in ops if op.kind == "ins" and not op.edge)
    score = max(0.0, 1.0 - errors / max(1, len(exp)))

    # 4. Issues: failed credible checks, one per sound, targets first.
    failed = sorted(
        ((chk, c, i) for chk, c, i, cred in found if not chk.ok and cred),
        key=lambda t: (t[1].key not in targets, t[1].priority, t[2]),
    )
    issues: list[Issue] = []
    seen: set[str] = set()
    for chk, c, _ in failed:
        if c.key in seen:
            continue
        seen.add(c.key)
        issues.append(Issue(c, chk.word, chk.heard))
        if len(issues) == max_issues:
            break

    return Assessment(
        score=round(score, 3),
        checks=tuple(chk for chk, *_ in found),
        issues=tuple(issues),
        passed=score >= pass_score and not issues,
        expected_str=" ".join(p.symbol for p in exp),
        heard_str=" ".join(h.symbol for h in heard),
    )
