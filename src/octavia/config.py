"""Application settings, loaded from environment variables (and `.env` in dev).

Single source of truth for configuration: the rest of the code never calls `os.getenv`.
Everything is validated once at startup, so a bad config fails fast with a clear message.
"""

from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator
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
