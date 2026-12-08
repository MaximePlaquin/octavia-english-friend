"""The LLM gateway: the SINGLE choke point every LLM call goes through.

    budget check → (maybe switch to the degraded model) → provider call under a hard deadline
    → cost computed → one `llm_calls` row written, success OR failure.

Nothing else in the app talks to a provider directly.
"""

import asyncio
from dataclasses import dataclass

import aiosqlite
import structlog

from octavia.config import Settings
from octavia.core import budget
from octavia.core.clock import Clock
from octavia.core.tokens import estimate_request
from octavia.llm import pricing
from octavia.llm.errors import BudgetExceeded, LLMAuthError, LLMError, LLMTimeout, LLMUnavailable
from octavia.llm.providers.anthropic import AnthropicProvider
from octavia.llm.providers.base import LLMProvider
from octavia.llm.providers.fake import FakeProvider
from octavia.llm.providers.openai_compat import OpenAICompatProvider
from octavia.llm.registry import Registry
from octavia.llm.types import ChatRequest, ChatResponse, ModelSpec, Usage
from octavia.memory import repo_llm_calls
from octavia.memory.repo_llm_calls import LLMCallRecord

log = structlog.get_logger()

_STATUS = {"end": "ok", "max_tokens": "truncated", "refusal": "refused", "other": "ok"}
# Roles that wait instead of spending once a cap's degraded zone (80 %) is reached: the rest of
# the budget is kept for the conversation. Their caller retries later.
DEFER_ON_DEGRADE = frozenset({"analyst"})


@dataclass(frozen=True)
class GatewayResult:
    response: ChatResponse
    spec: ModelSpec
    role: str | None
    cost_eur_micros: int


def build_providers(registry: Registry, settings: Settings) -> dict[str, LLMProvider]:
    """Instantiate one adapter per provider that has an API key (others are skipped)."""
    out: dict[str, LLMProvider] = {}
    for name, p in registry.providers.items():
        if p.kind == "fake":
            out[name] = FakeProvider()
            continue
        key = settings.api_key_for(name)
        if not key:
            continue
        if p.kind == "anthropic":
            out[name] = AnthropicProvider(key, settings.llm_timeout_s, settings.llm_max_retries)
        else:
            assert p.base_url
            out[name] = OpenAICompatProvider(
                name, p.base_url, key, settings.llm_timeout_s, settings.llm_max_retries
            )
    return out


class LLMGateway:
    def __init__(
        self,
        db: aiosqlite.Connection,
        registry: Registry,
        providers: dict[str, LLMProvider],
        settings: Settings,
        clock: Clock,
    ) -> None:
        self.db = db
        self.registry = registry
        self.providers = providers
        self.settings = settings
        self.clock = clock
        self.caps = budget.Caps.from_eur(
            settings.budget_daily_eur, settings.budget_monthly_eur, settings.budget_degraded_ratio
        )

    def has_provider(self, spec: ModelSpec) -> bool:
        return spec.provider in self.providers

    async def spent(self) -> tuple[int, int]:
        """(today, this month) in µ€, in the user's timezone."""
        now, tz = self.clock.now(), self.settings.tz
        day = await repo_llm_calls.spent_eur_micros(self.db, *budget.day_bounds(now, tz))
        month = await repo_llm_calls.spent_eur_micros(self.db, *budget.month_bounds(now, tz))
        return day, month

    def worst_case_eur(self, req: ChatRequest, spec: ModelSpec) -> int:
        usd = pricing.worst_case_usd_micros(estimate_request(req), req.max_tokens, spec)
        return pricing.to_eur_micros(usd, self.settings.usd_to_eur)

    async def complete(
        self,
        req: ChatRequest,
        *,
        purpose: str,
        role: str | None = None,
        model_alias: str | None = None,
        session_id: int | None = None,
        prompt_version: str | None = None,
        deadline_s: float | None = None,
        defer_on_degrade: bool = False,
    ) -> GatewayResult:
        """`defer_on_degrade`: in the degraded zone, refuse (BudgetExceeded) instead of switching
        to the degraded model. For optional work (analyst, proactive texts): the last part of the
        budget is kept for the conversation."""
        if (role is None) == (model_alias is None):
            raise ValueError("pass exactly one of role / model_alias")
        spec = self.registry.for_role(role) if role else self.registry.model(model_alias or "")

        # 1. Budget: spent + worst case of THIS call must stay under both caps.
        spent_day, spent_month = await self.spent()
        decision = budget.decide(spent_day, spent_month, self.worst_case_eur(req, spec), self.caps)
        if decision == "degrade" and defer_on_degrade:
            log.warning("budget.deferred", purpose=purpose, spent_day=spent_day)
            raise BudgetExceeded(f"{purpose} deferred: degraded budget zone")
        if decision == "degrade" and role == "tutor" and "degraded" in self.registry.roles:
            spec, role = self.registry.for_role("degraded"), "degraded"
            log.warning("budget.degraded", model=spec.alias, spent_day=spent_day)
            decision = budget.decide(
                spent_day, spent_month, self.worst_case_eur(req, spec), self.caps
            )
        if decision == "degrade" and role in DEFER_ON_DEGRADE:
            log.warning("budget.deferred", role=role, spent_day=spent_day)
            raise BudgetExceeded(f"{role} deferred: degraded budget zone")
        if decision == "refuse":
            log.warning("budget.refused", spent_day=spent_day, spent_month=spent_month)
            raise BudgetExceeded(f"cap reached (today {spent_day} µ€, month {spent_month} µ€)")

        provider = self.providers.get(spec.provider)
        if provider is None:
            raise LLMAuthError(f"no API key configured for provider {spec.provider!r}")

        # 2. Call, under a hard wall-clock deadline (covers all retries).
        base = dict(
            purpose=purpose,
            role=role,
            session_id=session_id,
            provider=spec.provider,
            model=spec.model_id,
            prompt_version=prompt_version,
        )
        try:
            async with asyncio.timeout(deadline_s or self.settings.llm_hard_deadline_s):
                resp = await provider.complete(req, spec)
        except (TimeoutError, LLMError) as exc:
            err = LLMTimeout(str(exc)) if isinstance(exc, TimeoutError) else exc
            # A request that reached the provider may be billed even if it failed:
            # record a pessimistic estimate (input billed) so caps stay safe.
            billed = isinstance(err, LLMTimeout | LLMUnavailable)
            usd = (
                pricing.cost_usd_micros(Usage(input_tokens=estimate_request(req)), spec)
                if billed
                else 0
            )
            await self._record(
                base, "error", None, type(err).__name__, Usage(), usd, billed, None, None
            )
            log.error("llm.call_failed", model=spec.alias, error=type(err).__name__)
            raise err from exc

        # 3. Account.
        usd = pricing.cost_usd_micros(resp.usage, spec)
        eur = await self._record(
            base,
            _STATUS[resp.stop_reason],
            resp.raw_stop_reason,
            None,
            resp.usage,
            usd,
            False,
            resp.latency_ms,
            resp.request_id,
        )
        log.info(
            "llm.call",
            model=spec.alias,
            role=role,
            purpose=purpose,
            in_tok=resp.usage.input_tokens,
            cache_read=resp.usage.cache_read_tokens,
            cache_write=resp.usage.cache_write_tokens,
            out_tok=resp.usage.output_tokens,
            cost_eur=pricing.micros_to_eur(eur),
            latency_ms=resp.latency_ms,
            stop=resp.stop_reason,
        )
        return GatewayResult(resp, spec, role, eur)

    async def _record(
        self,
        base: dict,
        status: str,
        stop: str | None,
        error_type: str | None,
        usage: Usage,
        usd: int,
        estimate: bool,
        latency_ms: int | None,
        request_id: str | None,
    ) -> int:
        eur = pricing.to_eur_micros(usd, self.settings.usd_to_eur)
        await repo_llm_calls.insert(
            self.db,
            LLMCallRecord(
                **base,
                status=status,
                stop_reason=stop,
                error_type=error_type,
                input_tokens=usage.input_tokens,
                cache_read_tokens=usage.cache_read_tokens,
                cache_write_tokens=usage.cache_write_tokens,
                output_tokens=usage.output_tokens,
                cost_usd_micros=usd,
                usd_to_eur=self.settings.usd_to_eur,
                cost_eur_micros=eur,
                cost_is_estimate=estimate,
                latency_ms=latency_ms,
                request_id=request_id,
            ),
            created_at=self.clock.now().isoformat(timespec="seconds"),
        )
        return eur

    async def aclose(self) -> None:
        for p in self.providers.values():
            await p.aclose()
