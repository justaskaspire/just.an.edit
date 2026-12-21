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


def test_autosave_creates_revision_and_updates_timeline(manager):
    from core.models import Timeline

    project = manager.create_project("Autosave")
    timeline = Timeline(project_id=project.id, frame_rate=24, duration_seconds=12)

    revision = manager.autosave_timeline(timeline)

    assert revision.revision_number == 2
    assert revision.note == "Autosaved timeline"
    assert manager.database.get_timeline(project.id) == timeline
    assert manager.database.get_revision(project.id, 2) == revision


def test_restore_revision_restores_timeline_as_new_revision(manager):
    from core.models import Timeline

    project = manager.create_project("Recovery")
    changed = Timeline(project_id=project.id, frame_rate=60, duration_seconds=25)
    manager.autosave_timeline(changed)

    restored = manager.restore_revision(project.id, 1)

    assert restored.frame_rate == 30
    assert restored.duration_seconds == 0
    assert manager.database.get_timeline(project.id) == restored
    revisions = manager.database.list_revisions(project.id)
    assert [item.revision_number for item in revisions] == [1, 2, 3]
    assert revisions[-1].note == "Restored revision 1"


def test_restore_missing_revision_raises(manager):
    with pytest.raises(ValueError, match="Revision does not exist"):
        manager.restore_revision(uuid4(), 1)


def test_create_and_list_project_folders(manager):
    first = manager.create_folder("Travel")
    second = manager.create_folder("Family")

    assert {folder.id for folder in manager.list_folders()} == {first.id, second.id}
    assert [folder.name for folder in manager.list_folders()] == ["Family", "Travel"]


def test_create_folder_rejects_blank_name(manager):
    with pytest.raises(ValueError, match="Folder name cannot be empty"):
        manager.create_folder("   ")


def test_move_project_to_folder_and_back_to_unfiled(manager):
    project = manager.create_project("Trip")
    folder = manager.create_folder("Travel")

    moved = manager.move_project(project.id, folder.id)
    assert moved is not None
    assert moved.folder_id == folder.id
    assert manager.get_project(project.id).folder_id == folder.id

    unfiled = manager.move_project(project.id, None)
    assert unfiled is not None
    assert unfiled.folder_id is None


def test_move_project_rejects_unknown_folder(manager):
    project = manager.create_project("Trip")

    with pytest.raises(ValueError, match="Folder does not exist"):
        manager.move_project(project.id, uuid4())


def test_recover_project_rebuilds_missing_timeline_from_latest_revision(manager):
    import sqlite3
    from core.models import Timeline

    project = manager.create_project("Recover me")
    changed = Timeline(project_id=project.id, frame_rate=24, duration_seconds=18)
    manager.autosave_timeline(changed)

    connection = sqlite3.connect(manager.database.path)
    connection.execute("DELETE FROM timelines WHERE project_id = ?", (str(project.id),))
    connection.commit()
    connection.close()

    recovered = manager.recover_project(project.id)

    assert recovered is not None
    assert manager.database.get_timeline(project.id) == changed
    assert len(manager.database.list_revisions(project.id)) == 2


def test_recover_project_creates_initial_state_when_both_timeline_and_revision_missing(manager):
    from core.models import Project

    project = Project(title="Legacy project")
    manager.database.save_project(project)

    recovered = manager.recover_project(project.id)

    assert recovered == project
    timeline = manager.database.get_timeline(project.id)
    assert timeline is not None
    revisions = manager.database.list_revisions(project.id)
    assert len(revisions) == 1
    assert revisions[0].note == "Recovered project state"


def test_recover_projects_skips_archived_projects(manager):
    active = manager.create_project("Active")
    archived = manager.create_project("Archived")
    manager.archive_project(archived.id)

    recovered = manager.recover_projects()

    assert [project.id for project in recovered] == [active.id]


def test_create_project_rejects_blank_title(manager):
    with pytest.raises(ValueError, match="Project title cannot be empty"):
        manager.create_project("   ")


def test_archived_project_cannot_be_autosaved_or_restored(manager):
    from core.models import Timeline

    project = manager.create_project("Archived project")
    manager.archive_project(project.id)
    with pytest.raises(ValueError, match="Archived projects cannot be edited"):
        manager.autosave_timeline(Timeline(project_id=project.id))
    with pytest.raises(ValueError, match="active project"):
        manager.restore_revision(project.id, 1)
