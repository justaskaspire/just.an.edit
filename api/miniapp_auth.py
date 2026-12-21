"""Telegram Mini App initData verification for backend API requests."""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from fastapi import Header, HTTPException, Request


def verify_telegram_init_data(
    init_data: str,
    bot_token: str,
    *,
    max_age_seconds: int = 24 * 60 * 60,
    now: int | None = None,
) -> dict:
    """Verify Telegram's signed initData and return its parsed user payload."""
    if not init_data or len(init_data) > 8192:
        raise ValueError("Missing or oversized Telegram initData")
    pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    values: dict[str, str] = {}
    for key, value in pairs:
        if key in values:
            raise ValueError("Duplicate initData field")
        values[key] = value
    supplied_hash = values.pop("hash", None)
    if not supplied_hash or len(supplied_hash) != 64:
        raise ValueError("Missing or invalid initData hash")
    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(values.items())
    )
    secret_key = hmac.new(
        b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256
    ).digest()
    expected_hash = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected_hash, supplied_hash):
        raise ValueError("Telegram initData signature is invalid")
    try:
        auth_date = int(values["auth_date"])
        user = json.loads(values["user"])
        user_id = int(user["id"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("Telegram initData user or auth_date is invalid") from exc
    current_time = int(time.time()) if now is None else now
    if auth_date > current_time + 60 or current_time - auth_date > max_age_seconds:
        raise ValueError("Telegram initData has expired")
    if user_id <= 0:
        raise ValueError("Telegram user ID is invalid")
    return {"user_id": user_id, "user": user, "auth_date": auth_date}


async def require_miniapp_owner(
    request: Request,
    authorization: str | None = Header(default=None),
) -> int:
    """Authenticate the signed Telegram user and enforce the configured owner."""
    settings = request.app.state.runtime.settings
    if not settings.bot_token or not settings.owner_telegram_id:
        raise HTTPException(status_code=503, detail="Mini App authentication is not configured")
    if not authorization or not authorization.startswith("tma "):
        raise HTTPException(status_code=401, detail="Telegram Mini App authorization is required")
    try:
        identity = verify_telegram_init_data(authorization[4:], settings.bot_token)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid or expired Telegram authorization") from None
    if identity["user_id"] != settings.owner_telegram_id:
        raise HTTPException(status_code=403, detail="Owner access only")
    return identity["user_id"]
