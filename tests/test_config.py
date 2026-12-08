import pytest
from pydantic import ValidationError

from octavia.config import Settings


def make(**overrides: object) -> Settings:
    values: dict[str, object] = {"telegram_bot_token": "123:abc", "allowed_user_id": 42}
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def test_valid_settings_and_defaults() -> None:
    s = make()
    assert s.allowed_user_id == 42
    assert s.max_input_chars == 2000
    assert s.tz.key == "Europe/Paris"


def test_token_is_secret() -> None:
    s = make()
    assert "123:abc" not in repr(s)
    assert s.telegram_bot_token.get_secret_value() == "123:abc"


@pytest.mark.parametrize(
    "overrides",
    [
        {"allowed_user_id": 0},
        {"tz_name": "Mars/Olympus_Mons"},
        {"log_format": "xml"},
        {"max_input_chars": -1},
    ],
)
def test_invalid_settings_fail_fast(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make(**overrides)
