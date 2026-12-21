"""Shared application runtime initialization and project services."""

from dataclasses import dataclass
import time
from pathlib import Path
from uuid import UUID

from core.config import Settings
from core.database import Database
from core.services.media_library import MediaLibrary
from core.services.media_storage import MediaStorage
from core.services.project_manager import ProjectManager
from core.services.timeline_editor import TimelineEditor
from editor.project_renderer import ProjectRenderService


@dataclass(slots=True)
class Runtime:
    """Resources shared by the HTTP API and Telegram bot."""

    settings: Settings
    database: Database
    media_storage: MediaStorage
    media_library: MediaLibrary
    project_manager: ProjectManager
    timeline_editor: TimelineEditor
    render_service: ProjectRenderService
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
            timeline_editor=TimelineEditor(database),
            render_service=ProjectRenderService(database, storage, settings.data_dir / "rendered"),
        )

    def initialize(self) -> None:
        """Prepare persistent directories and initialize the database schema."""
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        (self.settings.data_dir / "tmp").mkdir(parents=True, exist_ok=True)
        (self.settings.data_dir / "media").mkdir(parents=True, exist_ok=True)
        (self.settings.data_dir / "rendered").mkdir(parents=True, exist_ok=True)
        Path(self.settings.database_path).parent.mkdir(parents=True, exist_ok=True)
        self.database.initialize()
        self.cleanup_stale_temporary_files()
        active = self.project_manager.recover_projects()
        if active:
            self.active_project_id = active[0].id

    def cleanup_stale_temporary_files(self, *, max_age_seconds: int = 24 * 60 * 60) -> int:
        """Remove abandoned temporary upload files from previous process runs."""
        temporary_dir = self.settings.data_dir / "tmp"
        cutoff = time.time() - max_age_seconds
        removed = 0
        for path in temporary_dir.iterdir():
            try:
                if path.is_file() and not path.is_symlink() and path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except OSError:
                continue
        return removed

    def close(self) -> None:
        """Release runtime resources during application shutdown."""
        self.database.close()
