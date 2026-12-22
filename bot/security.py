"""Owner-only access checks for Telegram updates."""


def is_owner(user_id: int | None, owner_telegram_id: int | None) -> bool:
    """Return true only when both IDs exist and match."""
    return (
        user_id is not None
        and owner_telegram_id is not None
        and user_id == owner_telegram_id
    )
