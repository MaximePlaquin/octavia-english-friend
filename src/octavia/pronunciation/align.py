"""Align expected and heard phone sequences (Needleman-Wunsch, dynamic programming).

Semi-global: insertions before the first or after the last expected phone are free (an "um",
a breath, "okay" at the end). Substitutions listed as known confusions are cheap, so θ→s
aligns as one substitution instead of a deletion plus an insertion.
"""

from octavia.pronunciation.phones import equivalent, is_vowel
from octavia.pronunciation.types import AlignOp

INDEL = 1.0


def sub_cost(e: str, h: str, confusable: frozenset[frozenset[str]]) -> float:
    if equivalent(e, h):
        return 0.0
    if frozenset((e, h)) in confusable:
        return 0.4
    return 0.7 if is_vowel(e) == is_vowel(h) else 1.2


def align(
    exp: list[str], heard: list[str], confusable: frozenset[frozenset[str]] = frozenset()
) -> list[AlignOp]:
    n, m = len(exp), len(heard)
    inf = float("inf")
    d = [[inf] * (m + 1) for _ in range(n + 1)]
    for j in range(m + 1):
        d[0][j] = 0.0  # leading insertions are free
    for i in range(1, n + 1):
        d[i][0] = d[i - 1][0] + INDEL
        for j in range(1, m + 1):
            d[i][j] = min(
                d[i - 1][j - 1] + sub_cost(exp[i - 1], heard[j - 1], confusable),
                d[i - 1][j] + INDEL,  # deletion: expected phone not said
                d[i][j - 1] + INDEL,  # insertion: extra phone said
            )
    # Trailing insertions are free; on a tie, consume as much of the heard side as possible
    # (prefer "said an extra vowel" over "skipped the last sound").
    best = min(d[n])
    j_end = max(j for j in range(m + 1) if abs(d[n][j] - best) < 1e-9)

    ops: list[AlignOp] = [
        AlignOp("ins", None, j, after=n - 1, edge=True) for j in range(m - 1, j_end - 1, -1)
    ]
    i, j = n, j_end
    while i > 0 or j > 0:
        if i == 0:
            ops.append(AlignOp("ins", None, j - 1, after=-1, edge=True))
            j -= 1
            continue
        if j > 0:
            c = sub_cost(exp[i - 1], heard[j - 1], confusable)
            if abs(d[i][j] - (d[i - 1][j - 1] + c)) < 1e-9:
                kind = "match" if equivalent(exp[i - 1], heard[j - 1]) else "sub"
                ops.append(AlignOp(kind, i - 1, j - 1))
                i, j = i - 1, j - 1
                continue
            if abs(d[i][j] - (d[i][j - 1] + INDEL)) < 1e-9:
                ops.append(AlignOp("ins", None, j - 1, after=i - 1))
                j -= 1
                continue
        ops.append(AlignOp("del", i - 1, None))
        i -= 1
    ops.reverse()
    return ops
