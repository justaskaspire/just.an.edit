"""Application service for project lifecycle and revision operations."""

from uuid import UUID

from core.database import Database
from core.models import (
    Project,
    ProjectFolder,
    ProjectRevision,
    ProjectStatus,
    Timeline,
)
from core.models.entities import utc_now


class ProjectManager:
    """Coordinates project lifecycle, timeline autosaves, and revisions."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def create_project(self, title: str) -> Project:
        project = Project(title=title)
        timeline = Timeline(project_id=project.id)
        self.database.save_project(project)
        self.database.save_timeline(timeline)
        self.database.save_revision(
            ProjectRevision(
                project_id=project.id,
                revision_number=1,
                timeline_snapshot=timeline.model_dump(mode="json"),
                note="Project created",
            )
        )
        return project

    def list_projects(self, *, include_archived: bool = True) -> list[Project]:
        return self.database.list_projects(include_archived=include_archived)

    def get_project(self, project_id: UUID) -> Project | None:
        return self.database.get_project(project_id)

    def archive_project(self, project_id: UUID) -> Project | None:
        project = self.database.get_project(project_id)
        if project is None:
            return None
        project.status = ProjectStatus.ARCHIVED
        project.updated_at = utc_now()
        self.database.save_project(project)
        return project


    def create_folder(self, name: str) -> ProjectFolder:
        """Create a named folder for organizing projects."""
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Folder name cannot be empty")
        folder = ProjectFolder(name=clean_name)
        self.database.save_project_folder(folder)
        return folder

    def list_folders(self) -> list[ProjectFolder]:
        return self.database.list_project_folders()

    def move_project(
        self, project_id: UUID, folder_id: UUID | None
    ) -> Project | None:
        """Move a project to a folder, or to the unfiled collection."""
        project = self.database.get_project(project_id)
        if project is None:
            return None
        if folder_id is not None and self.database.get_project_folder(folder_id) is None:
            raise ValueError("Folder does not exist")
        project.folder_id = folder_id
        project.updated_at = utc_now()
        self.database.save_project(project)
        return project

    def autosave_timeline(
        self, timeline: Timeline, *, note: str | None = None
    ) -> ProjectRevision:
        """Save current timeline state and append a recoverable revision."""
        if self.database.get_project(timeline.project_id) is None:
            raise ValueError("Project does not exist")
        return self.database.save_timeline_revision(timeline, note=note)

    def restore_revision(
        self, project_id: UUID, revision_number: int
    ) -> Timeline:
        """Restore a prior timeline as a new revision, preserving history."""
        revision = self.database.get_revision(project_id, revision_number)
        if revision is None:
            raise ValueError("Revision does not exist")
        timeline = Timeline.model_validate(revision.timeline_snapshot)
        if timeline.project_id != project_id:
            raise ValueError("Revision belongs to a different project")
        self.database.save_timeline_revision(
            timeline, note=f"Restored revision {revision_number}"
        )
        return timeline
