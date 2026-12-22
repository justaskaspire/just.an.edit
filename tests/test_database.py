import sqlite3
from uuid import uuid4

import pytest

from core.database import Database
from core.models import (
    Clip,
    MediaAsset,
    MediaKind,
    Project,
    ProjectRevision,
    RenderJob,
    Timeline,
    Track,
    TrackKind,
)


@pytest.fixture
def database(tmp_path):
    db = Database(tmp_path / "test.sqlite3")
    db.initialize()
    return db


def test_project_round_trip(database):
    project = Project(title="Weekend edit")

    database.save_project(project)
    loaded = database.get_project(project.id)

    assert loaded == project


def test_media_asset_round_trip(database):
    project = Project(title="Media project")
    database.save_project(project)
    asset = MediaAsset(
        project_id=project.id,
        kind=MediaKind.VIDEO,
        original_filename="scene.mp4",
        storage_key="projects/example/scene.mp4",
        size_bytes=1024,
        duration_seconds=12.5,
    )

    database.save_media_asset(asset)

    assert database.list_media_assets(project.id) == [asset]


def test_timeline_round_trip_preserves_nested_tracks_and_clips(database):
    project = Project(title="Timeline project")
    database.save_project(project)
    timeline = Timeline(
        project_id=project.id,
        frame_rate=30,
        tracks=[
            Track(
                name="Main video",
                kind=TrackKind.VIDEO,
                clips=[
                    Clip(
                        asset_id=uuid4(),
                        timeline_start=1.25,
                        source_in=2,
                        source_out=8,
                    )
                ],
            )
        ],
    )

    database.save_timeline(timeline)

    assert database.get_timeline(project.id) == timeline


def test_render_job_round_trip(database):
    project = Project(title="Render project")
    database.save_project(project)
    job = RenderJob(project_id=project.id)

    database.save_render_job(job)

    assert database.get_render_job(job.id) == job


def test_revision_round_trip_and_unique_revision_number(database):
    project = Project(title="Revision project")
    database.save_project(project)
    revision = ProjectRevision(
        project_id=project.id,
        revision_number=1,
        timeline_snapshot={"tracks": [], "frame_rate": 30},
    )

    database.save_revision(revision)

    assert database.list_revisions(project.id) == [revision]
    with pytest.raises(sqlite3.IntegrityError):
        database.save_revision(
            ProjectRevision(
                project_id=project.id,
                revision_number=1,
                timeline_snapshot={},
            )
        )


def test_foreign_keys_prevent_orphan_media(database):
    asset = MediaAsset(
        project_id=uuid4(),
        kind=MediaKind.IMAGE,
        original_filename="cover.jpg",
        storage_key="uploads/cover.jpg",
        size_bytes=200,
    )

    with pytest.raises(sqlite3.IntegrityError):
        database.save_media_asset(asset)



def test_in_memory_database_persists_across_repository_connections():
    db = Database(":memory:")
    project = Project(title="In-memory project")

    db.initialize()
    db.save_project(project)

    assert db.get_project(project.id) == project

    db.close()


def test_project_bundle_write_rolls_back_on_foreign_key_failure(database):
    project = Project(title="Invalid folder", folder_id=uuid4())
    timeline = Timeline(project_id=project.id)
    revision = ProjectRevision(
        project_id=project.id,
        revision_number=1,
        timeline_snapshot=timeline.model_dump(mode="json"),
    )

    with pytest.raises(sqlite3.IntegrityError):
        database.save_project_bundle(project, timeline, [], revision)

    assert database.get_project(project.id) is None


def test_initialize_migrates_existing_projects_table(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE projects (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )"""
    )
    connection.commit()
    connection.close()

    database = Database(path)
    database.initialize()
    try:
        connection = sqlite3.connect(path)
        columns = {row[1] for row in connection.execute("PRAGMA table_info(projects)")}
        connection.close()
        assert "folder_id" in columns
    finally:
        database.close()
