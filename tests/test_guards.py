from octavia.bot.guards import is_authorized, is_too_long


def test_only_allowed_user_in_private_chat() -> None:
    assert is_authorized(42, "private", allowed_user_id=42)
    assert not is_authorized(7, "private", allowed_user_id=42)  # stranger
    assert not is_authorized(42, "group", allowed_user_id=42)  # right user, wrong chat
    assert not is_authorized(None, None, allowed_user_id=42)  # no user (channel post…)


def test_input_cap() -> None:
    assert not is_too_long("hello", max_chars=10)
    assert not is_too_long("x" * 10, max_chars=10)
    assert is_too_long("x" * 11, max_chars=10)
    assert not is_too_long(None, max_chars=10)  # non-text messages are not capped here
