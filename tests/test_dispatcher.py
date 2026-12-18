import pytest

from bot.dispatcher import create_dispatcher
from core.config import Settings


def test_dispatcher_requires_owner_id():
    with pytest.raises(ValueError, match="OWNER_TELEGRAM_ID"):
        create_dispatcher(Settings())


def test_dispatcher_builds_for_configured_owner():
    dispatcher = create_dispatcher(Settings(owner_telegram_id=123456))

    assert dispatcher is not None
