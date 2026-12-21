"""Application entry point for the HTTP API."""

import os

import uvicorn

from core.config import get_settings


def main() -> None:
    settings = get_settings()
    # FadeHost injects PORT for public web apps. Fall back to the local
    # development setting when running outside a hosting platform.
    port = int(os.environ.get("PORT", settings.api_port))
    uvicorn.run(
        "api.app:app",
        host="0.0.0.0" if os.environ.get("PORT") else settings.api_host,
        port=port,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
