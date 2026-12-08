"""CTC greedy decoding (numpy only, pure).

A CTC model outputs, for every ~20 ms frame, a probability for each token plus a "blank"
(here <pad>). Greedy decoding: take the best token per frame, merge consecutive repeats,
drop blanks. "aa_a" → "a a" (a blank separates two real repeats), "aaa" → "a".
"""

import numpy as np
from numpy.typing import NDArray


def ctc_greedy(
    logits: NDArray[np.float32], id2tok: dict[int, str], pad_id: int, frame_s: float
) -> list[tuple[str, float, float, float]]:
    """(frames, vocab) logits → [(token, mean prob, start_s, end_s)]."""
    if logits.size == 0:
        return []
    z = logits - logits.max(axis=-1, keepdims=True)
    probs = np.exp(z)
    probs /= probs.sum(axis=-1, keepdims=True)
    best = probs.argmax(axis=-1)
    out: list[tuple[str, float, float, float]] = []
    start = 0
    for t in range(1, len(best) + 1):
        if t < len(best) and best[t] == best[start]:
            continue
        tok = int(best[start])
        if tok != pad_id and tok in id2tok and not id2tok[tok].startswith("<"):
            p = float(probs[start:t, tok].mean())
            out.append((id2tok[tok], p, start * frame_s, t * frame_s))
        start = t
    return out
