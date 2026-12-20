"""Application service for project lifecycle operations."""

from core.database import Database
from core.models import (
    Project,
    ProjectRevision,
    ProjectStatus,
    Timeline,
)


class ProjectManager:
    """Coordinates project metadata, its initial timeline, and first revision."""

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

    def get_project(self, project_id) -> Project | None:
        return self.database.get_project(project_id)

    def archive_project(self, project_id) -> Project | None:
        project = self.database.get_project(project_id)
        if project is None:
            return None
        project.status = ProjectStatus.ARCHIVED
        from core.models.entities import utc_now

        project.updated_at = utc_now()
        self.database.save_project(project)
        return project
