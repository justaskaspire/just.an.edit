from bot.security import is_owner


def test_matching_owner_is_allowed():
    assert is_owner(12345, 12345)


def test_different_user_is_rejected():
    assert not is_owner(12345, 67890)


def test_missing_user_or_owner_is_rejected():
    assert not is_owner(None, 12345)
    assert not is_owner(12345, None)
    assert not is_owner(None, None)
