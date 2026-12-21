"""Coordinates media files with project metadata persistence."""

from pathlib import Path
from typing import BinaryIO
from uuid import UUID, uuid4

from core.database import Database
from core.models import MediaAsset, MediaKind, Project, ProjectRevision, ProjectStatus, Timeline
from core.services.media_storage import MediaStorage


class MediaLibrary:
    def __init__(self, database: Database, storage: MediaStorage) -> None:
        self.database = database
        self.storage = storage

    def add_media(
        self,
        project_id: UUID,
        source: BinaryIO,
        *,
        original_filename: str,
        kind: MediaKind,
        mime_type: str | None = None,
    ) -> MediaAsset:
        project = self.database.get_project(project_id)
        if project is None or project.status != ProjectStatus.ACTIVE:
            raise ValueError("An active project is required before adding media")

        safe_name = Path(original_filename.replace("\\", "/")).name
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



    def add_media_file(
        self,
        project_id: UUID,
        source_path: str | Path,
        *,
        original_filename: str,
        kind: MediaKind,
        mime_type: str | None = None,
    ) -> MediaAsset:
        """Adopt a downloaded temporary file without a second disk-sized copy."""
        project = self.database.get_project(project_id)
        if project is None or project.status != ProjectStatus.ACTIVE:
            raise ValueError("An active project is required before adding media")
        safe_name = Path(original_filename.replace("\\", "/")).name
        if not safe_name or safe_name in {".", ".."}:
            raise ValueError("A valid original filename is required")
        storage_key, size_bytes = self.storage.adopt_file(
            project_id, source_path, original_filename=safe_name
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

    def duplicate_project(self, project_id: UUID, *, title: str | None = None) -> Project:
        """Clone a project, copying media into independent files and remapping clips."""
        source_project = self.database.get_project(project_id)
        if source_project is None or source_project.status != ProjectStatus.ACTIVE:
            raise ValueError("An active source project is required")

        source_timeline = self.database.get_timeline(project_id)
        if source_timeline is None:
            # Older or manually imported projects may not yet have a timeline row.
            source_timeline = Timeline(project_id=project_id)

        new_project = Project(
            title=(title if title is not None else f"{source_project.title} copy"),
            folder_id=source_project.folder_id,
        )
        asset_id_map = {}
        copied_keys: list[str] = []
        new_assets: list[MediaAsset] = []
        try:
            for asset in self.database.list_media_assets(project_id):
                storage_key, size_bytes = self.storage.copy_to_project(
                    asset.storage_key,
                    new_project.id,
                    original_filename=asset.original_filename,
                )
                copied_keys.append(storage_key)
                cloned_asset = MediaAsset.model_validate({
                    **asset.model_dump(mode="json"),
                    "id": str(uuid4()),
                    "project_id": str(new_project.id),
                    "storage_key": storage_key,
                    "size_bytes": size_bytes,
                })
                asset_id_map[str(asset.id)] = str(cloned_asset.id)
                new_assets.append(cloned_asset)

            timeline_data = source_timeline.model_dump(mode="json")
            timeline_data["id"] = str(uuid4())
            timeline_data["project_id"] = str(new_project.id)
            for track in timeline_data["tracks"]:
                for clip in track["clips"]:
                    old_asset_id = clip["asset_id"]
                    if old_asset_id not in asset_id_map:
                        raise ValueError("Timeline references media missing from the project")
                    clip["asset_id"] = str(asset_id_map[old_asset_id])
            cloned_timeline = Timeline.model_validate(timeline_data)
            initial_revision = ProjectRevision(
                project_id=new_project.id,
                revision_number=1,
                timeline_snapshot=cloned_timeline.model_dump(mode="json"),
                note=f"Duplicated from {source_project.title}",
            )
            self.database.save_project_bundle(
                new_project, cloned_timeline, new_assets, initial_revision
            )
        except Exception:
            for key in copied_keys:
                self.storage.delete(key)
            raise
        return new_project

    def list_media(self, project_id: UUID) -> list[MediaAsset]:
        if self.database.get_project(project_id) is None:
            raise ValueError("Project does not exist")
        return self.database.list_media_assets(project_id)
