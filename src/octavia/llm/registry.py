"""Loads config/models.toml: providers, models (prices + params), roles, bake-off candidates.

The file is committed (no secrets). API keys stay in .env (see config.Settings).
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from octavia.llm.types import ModelSpec

ProviderKind = Literal["anthropic", "openai_compat", "fake"]
ROLES = ("tutor", "degraded", "analyst")


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    kind: ProviderKind
    base_url: str | None = None


@dataclass(frozen=True)
class Registry:
    providers: dict[str, ProviderSpec]
    models: dict[str, ModelSpec]
    roles: dict[str, str]  # role -> model alias
    bakeoff_candidates: tuple[str, ...]

    def model(self, alias: str) -> ModelSpec:
        try:
            return self.models[alias]
        except KeyError:
            raise KeyError(f"unknown model alias {alias!r} (see config/models.toml)") from None

    def for_role(self, role: str) -> ModelSpec:
        if role not in self.roles:
            raise KeyError(f"no model configured for role {role!r} in [roles]")
        return self.model(self.roles[role])

    def provider_of(self, spec: ModelSpec) -> ProviderSpec:
        return self.providers[spec.provider]


class RegistryError(ValueError):
    pass


def parse_registry(data: dict) -> Registry:
    providers: dict[str, ProviderSpec] = {}
    for name, p in data.get("providers", {}).items():
        kind = p.get("kind")
        if kind not in ("anthropic", "openai_compat", "fake"):
            raise RegistryError(f"provider {name!r}: unknown kind {kind!r}")
        if kind == "openai_compat" and not p.get("base_url"):
            raise RegistryError(f"provider {name!r}: openai_compat needs a base_url")
        providers[name] = ProviderSpec(name=name, kind=kind, base_url=p.get("base_url"))

    models: dict[str, ModelSpec] = {}
    for alias, m in data.get("models", {}).items():
        if m.get("provider") not in providers:
            raise RegistryError(f"model {alias!r}: unknown provider {m.get('provider')!r}")
        try:
            models[alias] = ModelSpec(
                alias=alias,
                provider=m["provider"],
                model_id=m["model_id"],
                input_usd_per_mtok=float(m["input_usd_per_mtok"]),
                output_usd_per_mtok=float(m["output_usd_per_mtok"]),
                cache_read_usd_per_mtok=float(m.get("cache_read_usd_per_mtok", 0)),
                cache_write_usd_per_mtok=float(m.get("cache_write_usd_per_mtok", 0)),
                params=dict(m.get("params", {})),
                prices_checked_on=str(m.get("prices_checked_on", "")),
            )
        except KeyError as exc:
            raise RegistryError(f"model {alias!r}: missing field {exc}") from None

    roles = dict(data.get("roles", {}))
    for role, alias in roles.items():
        if role not in ROLES:
            raise RegistryError(f"unknown role {role!r} (expected one of {ROLES})")
        if alias not in models:
            raise RegistryError(f"role {role!r} points to unknown model {alias!r}")

    candidates = tuple(data.get("bakeoff", {}).get("candidates", ()))
    for alias in candidates:
        if alias not in models:
            raise RegistryError(f"bake-off candidate {alias!r} is not a known model")

    return Registry(providers, models, roles, candidates)


def load_registry(path: Path) -> Registry:
    with path.open("rb") as f:
        return parse_registry(tomllib.load(f))
