import pytest
from pydantic import ValidationError

from tests.conftest import make_settings


def test_valid_settings_and_defaults() -> None:
    s = make_settings()
    assert s.allowed_user_id == 42
    assert s.max_input_chars == 2000
    assert s.tz.key == "Europe/Paris"
    assert s.budget_monthly_eur == 15.0


def test_token_is_secret() -> None:
    s = make_settings(anthropic_api_key="sk-secret")
    assert "123:abc" not in repr(s)
    assert "sk-secret" not in repr(s)
    assert s.telegram_bot_token.get_secret_value() == "123:abc"
    assert s.api_key_for("anthropic") == "sk-secret"
    assert s.api_key_for("openai") is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"allowed_user_id": 0},
        {"tz_name": "Mars/Olympus_Mons"},
        {"log_format": "xml"},
        {"max_input_chars": -1},
        {"budget_monthly_eur": 51},  # 50 € is the absolute ceiling
        {"budget_daily_eur": 20, "budget_monthly_eur": 15},
        {"budget_degraded_ratio": 1.5},
    ],
)
def test_invalid_settings_fail_fast(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_settings(**overrides)
