"""aiogram dispatcher construction."""

from aiogram import Dispatcher

from bot.handlers.messages import create_message_router
from core.config import Settings


def create_dispatcher(settings: Settings) -> Dispatcher:
    """Build a dispatcher with owner-only message handlers."""
    if settings.owner_telegram_id is None:
        raise ValueError("OWNER_TELEGRAM_ID is required when the bot is enabled")

    dispatcher = Dispatcher()
    dispatcher.include_router(
        create_message_router(settings.owner_telegram_id)
    )
    return dispatcher
