"""Shared application runtime initialization."""

from dataclasses import dataclass
from pathlib import Path

from core.config import Settings
from core.database import Database


@dataclass(slots=True)
class Runtime:
    """Resources shared by the HTTP API and Telegram bot."""

    settings: Settings
    database: Database

    @classmethod
    def from_settings(cls, settings: Settings) -> "Runtime":
        return cls(settings=settings, database=Database(settings.database_path))

    def initialize(self) -> None:
        """Prepare persistent directories and initialize the database schema."""
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        Path(self.settings.database_path).parent.mkdir(parents=True, exist_ok=True)
        self.database.initialize()

    def close(self) -> None:
        """Release runtime resources during application shutdown."""
        self.database.close()
