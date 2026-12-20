from uuid import uuid4

import pytest

from core.database import Database
from core.models import ProjectStatus
from core.services.project_manager import ProjectManager


@pytest.fixture
def manager(tmp_path):
    database = Database(tmp_path / "projects.sqlite3")
    database.initialize()
    yield ProjectManager(database)
    database.close()


def test_create_project_creates_default_timeline_and_first_revision(manager):
    project = manager.create_project("Travel edit")

    assert manager.get_project(project.id) == project
    timeline = manager.database.get_timeline(project.id)
    assert timeline is not None
    assert timeline.project_id == project.id

    revisions = manager.database.list_revisions(project.id)
    assert len(revisions) == 1
    assert revisions[0].revision_number == 1
    assert revisions[0].note == "Project created"


def test_list_projects_can_exclude_archived_projects(manager):
    active = manager.create_project("Active")
    archived = manager.create_project("Archived")
    manager.archive_project(archived.id)

    assert {p.id for p in manager.list_projects(include_archived=False)} == {active.id}
    assert {p.id for p in manager.list_projects()} == {active.id, archived.id}


def test_archive_missing_project_returns_none(manager):
    assert manager.archive_project(uuid4()) is None


def test_archive_project_updates_status(manager):
    project = manager.create_project("To archive")

    archived = manager.archive_project(project.id)

    assert archived is not None
    assert archived.status == ProjectStatus.ARCHIVED
