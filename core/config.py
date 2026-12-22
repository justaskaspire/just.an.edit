"""Typed application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bot_token: str | None = None
    owner_telegram_id: int | None = None
    miniapp_url: str | None = None
    app_env: str = "development"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, ge=1, le=65535)
    data_dir: Path = Path("data")
    database_path: Path = Path("data/just_an_edit.sqlite3")
    max_media_bytes: int = Field(default=512 * 1024 * 1024, ge=1)
    # Optional; only used when a request explicitly opts into external visual analysis.
    openrouter_api_key: str | None = None
    openrouter_vision_model: str = "openrouter/free"
    openrouter_text_model: str = "openrouter/free"
    openrouter_paid_billing_enabled: bool = False
    # Optional Groq credentials; adapter is not auto-enabled.
    groq_api_key: str | None = None
    groq_text_model: str = "openai/gpt-oss-20b"
    groq_free_tier_confirmed: bool = False
    groq_approved_model_ids: str = ""
    groq_paid_billing_enabled: bool = False
    # Optional Gemini credentials; Free-tier data-use consent is explicit.
    gemini_api_key: str | None = None
    gemini_text_model: str = "gemini-3.8-flash"
    gemini_free_tier_confirmed: bool = False
    gemini_approved_model_ids: str = ""
    gemini_paid_billing_enabled: bool = False
    gemini_allow_google_data_use: bool = False
    # Optional Cloudflare Workers AI credentials; adapter is not auto-enabled.
    cloudflare_account_id: str | None = None
    cloudflare_api_token: str | None = None
    cloudflare_text_model: str = "@cf/zai-org/glm-4.7-flash"
    # True only after verifying Workers Free access without a payment card.
    cloudflare_free_plan_confirmed: bool = False
    cloudflare_paid_billing_enabled: bool = False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
