import pytest

from bot.dispatcher import create_dispatcher
from core.config import Settings
from core.runtime import Runtime


def test_dispatcher_requires_owner_id(tmp_path):
    runtime = Runtime.from_settings(Settings(data_dir=tmp_path / "data"))
    with pytest.raises(ValueError, match="OWNER_TELEGRAM_ID"):
        create_dispatcher(Settings(), runtime)
    runtime.close()


def test_dispatcher_builds_for_configured_owner(tmp_path):
    runtime = Runtime.from_settings(Settings(data_dir=tmp_path / "data"))
    dispatcher = create_dispatcher(Settings(owner_telegram_id=123456), runtime)

    assert dispatcher is not None
    runtime.close()
