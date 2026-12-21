"""Shared application runtime initialization and project services."""

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from core.config import Settings
from core.database import Database
from core.services.media_library import MediaLibrary
from core.services.media_storage import MediaStorage
from core.services.project_manager import ProjectManager


@dataclass(slots=True)
class Runtime:
    """Resources shared by the HTTP API and Telegram bot."""

    settings: Settings
    database: Database
    media_storage: MediaStorage
    media_library: MediaLibrary
    project_manager: ProjectManager
    active_project_id: UUID | None = None

    @classmethod
    def from_settings(cls, settings: Settings) -> "Runtime":
        database = Database(settings.database_path)
        storage = MediaStorage(
            settings.data_dir / "media",
            max_bytes=settings.max_media_bytes,
        )
        return cls(
            settings=settings,
            database=database,
            media_storage=storage,
            media_library=MediaLibrary(database, storage),
            project_manager=ProjectManager(database),
        )

    def initialize(self) -> None:
        """Prepare persistent directories and initialize the database schema."""
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        (self.settings.data_dir / "tmp").mkdir(parents=True, exist_ok=True)
        (self.settings.data_dir / "media").mkdir(parents=True, exist_ok=True)
        Path(self.settings.database_path).parent.mkdir(parents=True, exist_ok=True)
        self.database.initialize()
        active = self.project_manager.list_projects(include_archived=False)
        if active:
            self.active_project_id = active[0].id

    def close(self) -> None:
        """Release runtime resources during application shutdown."""
        self.database.close()
