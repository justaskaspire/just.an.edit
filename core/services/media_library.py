"""Coordinates media files with project metadata persistence."""

from pathlib import Path
from typing import BinaryIO

from core.database import Database
from core.models import MediaAsset, MediaKind, ProjectStatus
from core.services.media_storage import MediaStorage


class MediaLibrary:
    def __init__(self, database: Database, storage: MediaStorage) -> None:
        self.database = database
        self.storage = storage

    def add_media(
        self,
        project_id,
        source: BinaryIO,
        *,
        original_filename: str,
        kind: MediaKind,
        mime_type: str | None = None,
    ) -> MediaAsset:
        project = self.database.get_project(project_id)
        if project is None or project.status != ProjectStatus.ACTIVE:
            raise ValueError("An active project is required before adding media")

        safe_name = Path(original_filename).name
        if not safe_name or safe_name in {".", ".."}:
            raise ValueError("A valid original filename is required")

        storage_key, size_bytes = self.storage.save_stream(
            project_id,
            source,
            original_filename=safe_name,
        )
        asset = MediaAsset(
            project_id=project_id,
            kind=kind,
            original_filename=safe_name,
            storage_key=storage_key,
            mime_type=mime_type,
            size_bytes=size_bytes,
        )
        try:
            self.database.save_media_asset(asset)
        except Exception:
            self.storage.delete(storage_key)
            raise
        return asset

    def list_media(self, project_id) -> list[MediaAsset]:
        if self.database.get_project(project_id) is None:
            raise ValueError("Project does not exist")
        return self.database.list_media_assets(project_id)
