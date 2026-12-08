"""Cost accounting, in integer micro-units.

Nice property: prices are quoted in $ per MILLION tokens, so
    tokens × price_per_mtok  ==  cost in MICRO-dollars (µ$)
No division, no float accumulation. We round UP (ceil): estimates are pessimistic on purpose.
"""

import math

from octavia.llm.types import ModelSpec, Usage


def cost_usd_micros(usage: Usage, spec: ModelSpec) -> int:
    total = (
        usage.input_tokens * spec.input_usd_per_mtok
        + usage.output_tokens * spec.output_usd_per_mtok
        + usage.cache_read_tokens * spec.cache_read_usd_per_mtok
        + usage.cache_write_tokens * spec.cache_write_usd_per_mtok
    )
    return math.ceil(total)


def to_eur_micros(usd_micros: int, usd_to_eur: float) -> int:
    return math.ceil(usd_micros * usd_to_eur)


def worst_case_usd_micros(est_input_tokens: int, max_tokens: int, spec: ModelSpec) -> int:
    """Upper bound of one call: all input billed uncached + the full max_tokens of output."""
    return cost_usd_micros(Usage(input_tokens=est_input_tokens, output_tokens=max_tokens), spec)


def micros_to_eur(micros: int) -> float:
    return micros / 1_000_000
