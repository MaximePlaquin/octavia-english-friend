"""Application settings, loaded from environment variables (and `.env` in dev).

Single source of truth for configuration: the rest of the code never calls `os.getenv`.
Everything is validated once at startup, so a bad config fails fast with a clear message.
"""

from datetime import time
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def nudge_time_ok(t: time, window_minutes: int) -> bool:
    """Daytime only: no 3 a.m. pings, and never across midnight or a DST change."""
    start = t.hour * 60 + t.minute
    return start >= 7 * 60 and start + window_minutes <= 23 * 60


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

    # --- Voice (V2): local STT + TTS, 0 € per use ---
    voice_enabled: bool = True  # kill switch: voice notes get a "text me instead" reply
    models_dir: Path = Path("models")
    stt_model: str = "small"  # faster-whisper size; files in models/faster-whisper-<size>/
    stt_compute_type: str = "int8"  # int8 on CPU: ~2x faster, no audible quality loss
    stt_beam_size: int = Field(default=5, ge=1, le=10)
    stt_cpu_threads: int = Field(default=0, ge=0)  # 0 = let CTranslate2 decide
    stt_french_min_prob: float = Field(default=0.6, gt=0, le=1)  # below: transcribe as English
    tts_voice: str = "af_heart"
    tts_speed: float = Field(default=1.0, ge=0.5, le=2.0)
    tts_max_chars: int = Field(default=1200, gt=0)  # longer replies: spoken up to a sentence end
    max_voice_seconds: int = Field(default=120, gt=0)
    max_voice_bytes: int = Field(default=5_000_000, gt=0)

    # --- Pronunciation drills (V2b): local phoneme recognizer, 0 € per use ---
    pronounce_enabled: bool = True
    phoneme_model_variant: Literal["int8", "q4", "fp32"] = "int8"
    phoneme_cpu_threads: int = Field(default=0, ge=0)
    pronounce_round_size: int = Field(default=3, ge=1, le=10)
    pronounce_tries_per_sentence: int = Field(default=2, ge=1, le=3)
    pronounce_ttl_minutes: int = Field(default=15, gt=0)
    pronounce_max_issues: int = Field(default=2, ge=1, le=3)
    pronounce_pass_score: float = Field(default=0.8, gt=0, le=1)
    pronounce_min_confidence: float = Field(default=0.5, ge=0, le=1)  # unsure model → no report
    pronounce_misread_similarity: float = Field(default=0.5, gt=0, le=1)
    pronounce_off_target_similarity: float = Field(default=0.25, ge=0, le=1)
    pronounce_slow_speed: float = Field(default=0.8, ge=0.5, le=1.0)
    pronounce_max_attempt_seconds: int = Field(default=20, gt=0)
    pronounce_half_life_days: float = Field(default=14, gt=0)
    pronounce_explore: float = Field(default=0.25, ge=0, le=1)

    # --- Proactive messages (V3): Octavia texts first, at most once a day ---
    nudge_enabled: bool = True  # kill switch: the proactive worker is not started
    nudge_time: time = time(19, 0)  # local time (TZ_NAME); /nudge HH:MM overrides it
    nudge_window_minutes: int = Field(default=180, ge=15, le=300)  # missed slot: until 22:00
    nudge_reply_window_hours: float = Field(default=12, gt=0)  # opener attached to the reply
    nudge_max_unanswered: int = Field(default=3, ge=1)  # then back off
    nudge_backoff_days: int = Field(default=3, ge=1)
    nudge_llm_enabled: bool = True  # False: templates only (0 €)
    nudge_max_words: int = Field(default=45, ge=10, le=80)
    nudge_max_tokens: int = Field(default=150, gt=0, le=400)
    followup_max_age_days: int = Field(default=7, ge=0)
    weekly_review_enabled: bool = True
    weekly_review_weekday: int = Field(default=6, ge=0, le=6)  # 0 = Monday, 6 = Sunday
    proactive_tick_seconds: float = Field(default=60, ge=5)

    @property
    def phoneme_dir(self) -> Path:
        return self.models_dir / "wav2vec2-lv-60-espeak"

    @property
    def phoneme_model_path(self) -> Path:
        name = {"int8": "model_int8.onnx", "q4": "model_q4.onnx", "fp32": "model.onnx"}
        return self.phoneme_dir / "onnx" / name[self.phoneme_model_variant]

    @property
    def whisper_dir(self) -> Path:
        return self.models_dir / f"faster-whisper-{self.stt_model}"

    @property
    def kokoro_model_path(self) -> Path:
        return self.models_dir / "kokoro" / "kokoro-v1.0.onnx"

    @property
    def kokoro_voices_path(self) -> Path:
        return self.models_dir / "kokoro" / "voices-v1.0.bin"

    @model_validator(mode="after")
    def _nudge_window_in_daytime(self) -> "Settings":
        if not nudge_time_ok(self.nudge_time, self.nudge_window_minutes):
            raise ValueError("NUDGE_TIME + NUDGE_WINDOW_MINUTES must stay between 07:00 and 23:00")
        return self

    @model_validator(mode="after")
    def _similarity_order(self) -> "Settings":
        if self.pronounce_off_target_similarity >= self.pronounce_misread_similarity:
            raise ValueError(
                "PRONOUNCE_OFF_TARGET_SIMILARITY must be < PRONOUNCE_MISREAD_SIMILARITY"
            )
        return self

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
