"""Application settings, loaded from environment variables (and `.env` in dev).

Single source of truth for configuration: the rest of the code never calls `os.getenv`.
Everything is validated once at startup, so a bad config fails fast with a clear message.
"""

from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Telegram ---
    telegram_bot_token: SecretStr
    allowed_user_id: int = Field(gt=0, description="The only Telegram user the bot talks to.")

    # --- Storage ---
    database_path: Path = Path("data/octavia.db")

    # --- Logging ---
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["console", "json"] = "console"

    # --- Behaviour ---
    tz_name: str = "Europe/Paris"
    max_input_chars: int = Field(default=2000, gt=0)

    # --- LLM providers (only the ones you use) ---
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    mistral_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    models_config_path: Path = Path("config/models.toml")

    # --- LLM behaviour ---
    llm_timeout_s: float = Field(default=30, gt=0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)  # 2 → at most 3 attempts
    llm_hard_deadline_s: float = Field(default=60, gt=0)
    tutor_max_tokens: int = Field(default=400, gt=0, le=4000)
    history_token_budget: int = Field(default=1500, gt=0)
    session_idle_minutes: int = Field(default=20, gt=0)

    # --- Budget (EUR) ---
    budget_daily_eur: float = Field(default=1.0, gt=0)
    budget_monthly_eur: float = Field(default=15.0, gt=0, le=50)  # 50 € = absolute ceiling
    budget_degraded_ratio: float = Field(default=0.8, gt=0, le=1)
    # 1.0 is deliberately pessimistic (1 $ < 1 €): costs in € are slightly overestimated.
    usd_to_eur: float = Field(default=1.0, gt=0)
    bakeoff_cap_eur: float = Field(default=0.5, gt=0, le=5)

    # --- Memory in Octavia's prompt (V1c) ---
    memory_enabled: bool = True  # kill switch: no memory block in the tutor prompt

    # --- Analyst & memory (V1b) ---
    analyst_enabled: bool = True  # kill switch: no background worker, no analyst calls
    analyst_max_tokens: int = Field(default=3000, gt=0, le=8000)
    analyst_transcript_token_budget: int = Field(default=8000, gt=0)
    analyst_timeout_s: float = Field(default=90, gt=0)  # per provider attempt (long JSON)
    analyst_hard_deadline_s: float = Field(default=180, gt=0)  # retries included
    analyst_min_user_messages: int = Field(default=3, ge=1)  # below: skipped, no call
    analyst_min_user_words: int = Field(default=15, ge=1)
    analyst_max_attempts: int = Field(default=3, ge=1, le=5)
    analyst_retry_minutes: int = Field(default=30, gt=0)  # back-off after a failure/deferral
    analyst_max_age_days: int = Field(default=14, gt=0)  # older sessions: skipped
    analyst_sweep_seconds: float = Field(default=60, ge=5)
    analyst_sessions_per_sweep: int = Field(default=3, ge=1)
    weakness_half_life_days: float = Field(default=14, gt=0)

    @model_validator(mode="after")
    def _daily_below_monthly(self) -> "Settings":
        if self.budget_daily_eur > self.budget_monthly_eur:
            raise ValueError("BUDGET_DAILY_EUR must be <= BUDGET_MONTHLY_EUR")
        if self.analyst_hard_deadline_s < self.analyst_timeout_s:
            raise ValueError("ANALYST_HARD_DEADLINE_S must be >= ANALYST_TIMEOUT_S")
        return self

    def api_key_for(self, provider: str) -> str | None:
        secret: SecretStr | None = getattr(self, f"{provider}_api_key", None)
        return secret.get_secret_value() if secret else None

    @field_validator("tz_name")
    @classmethod
    def _valid_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"unknown timezone: {value!r}") from exc
        return value

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.tz_name)
