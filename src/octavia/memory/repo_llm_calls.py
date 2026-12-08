"""Repository for `llm_calls`: the ledger every budget decision is based on."""

from dataclasses import dataclass
from datetime import UTC, datetime

import aiosqlite


@dataclass(frozen=True)
class LLMCallRecord:
    purpose: str
    role: str | None
    session_id: int | None
    provider: str
    model: str
    prompt_version: str | None
    status: str
    stop_reason: str | None
    error_type: str | None
    input_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    output_tokens: int
    cost_usd_micros: int
    usd_to_eur: float
    cost_eur_micros: int
    cost_is_estimate: bool
    latency_ms: int | None
    request_id: str | None


async def insert(db: aiosqlite.Connection, rec: LLMCallRecord, created_at: str) -> int:
    cur = await db.execute(
        """
        INSERT INTO llm_calls (
            created_at, purpose, role, session_id, provider, model, prompt_version, status,
            stop_reason, error_type, input_tokens, cache_read_tokens, cache_write_tokens,
            output_tokens, cost_usd_micros, usd_to_eur, cost_eur_micros, cost_is_estimate,
            latency_ms, request_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            created_at,
            rec.purpose,
            rec.role,
            rec.session_id,
            rec.provider,
            rec.model,
            rec.prompt_version,
            rec.status,
            rec.stop_reason,
            rec.error_type,
            rec.input_tokens,
            rec.cache_read_tokens,
            rec.cache_write_tokens,
            rec.output_tokens,
            rec.cost_usd_micros,
            rec.usd_to_eur,
            rec.cost_eur_micros,
            int(rec.cost_is_estimate),
            rec.latency_ms,
            rec.request_id,
        ),
    )
    await db.commit()
    assert cur.lastrowid is not None
    return cur.lastrowid


async def spent_eur_micros(
    db: aiosqlite.Connection, start: datetime, end: datetime, purpose: str | None = None
) -> int:
    """Total cost of calls in [start, end). Bounds must be timezone-aware (converted to UTC)."""
    sql = (
        "SELECT COALESCE(SUM(cost_eur_micros), 0) FROM llm_calls"
        " WHERE created_at >= ? AND created_at < ?"
    )
    params: list[object] = [
        start.astimezone(UTC).isoformat(timespec="seconds"),
        end.astimezone(UTC).isoformat(timespec="seconds"),
    ]
    if purpose:
        sql += " AND purpose = ?"
        params.append(purpose)
    async with db.execute(sql, params) as cur:
        row = await cur.fetchone()
    return int(row[0]) if row else 0


async def last_call(db: aiosqlite.Connection) -> aiosqlite.Row | None:
    async with db.execute("SELECT * FROM llm_calls ORDER BY id DESC LIMIT 1") as cur:
        return await cur.fetchone()
