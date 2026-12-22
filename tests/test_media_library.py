from io import BytesIO

import pytest

from core.database import Database
from core.models import MediaKind
from core.services.media_library import MediaLibrary
from core.services.media_storage import MediaStorage


@pytest.fixture
def library(tmp_path):
    database = Database(tmp_path / "library.sqlite3")
    database.initialize()
    storage = MediaStorage(tmp_path / "media")
    yield database, MediaLibrary(database, storage)
    database.close()


def test_add_media_persists_file_and_metadata(library):
    database, media = library
    from core.models import Project

    project = Project(title="Media test")
    database.save_project(project)

    asset = media.add_media(
        project.id,
        BytesIO(b"image-bytes"),
        original_filename="cover.jpg",
        kind=MediaKind.IMAGE,
        mime_type="image/jpeg",
    )

    assert media.list_media(project.id) == [asset]
    assert (media.storage.root / asset.storage_key).read_bytes() == b"image-bytes"


def test_add_media_rejects_unknown_or_archived_project(library):
    database, media = library
    from core.models import Project, ProjectStatus

    with pytest.raises(ValueError, match="active project"):
        media.add_media(
            __import__("uuid").uuid4(),
            BytesIO(b"x"),
            original_filename="x.mp4",
            kind=MediaKind.VIDEO,
        )

    project = Project(title="Archived")
    project.status = ProjectStatus.ARCHIVED
    database.save_project(project)
    with pytest.raises(ValueError, match="active project"):
        media.add_media(
            project.id,
            BytesIO(b"x"),
            original_filename="x.mp4",
            kind=MediaKind.VIDEO,
        )


def test_list_media_rejects_unknown_project(library):
    _, media = library
    with pytest.raises(ValueError, match="does not exist"):
        media.list_media(__import__("uuid").uuid4())


def test_add_media_strips_client_path_from_filename(library):
    database, media = library
    from core.models import Project

    project = Project(title="Filename test")
    database.save_project(project)
    asset = media.add_media(
        project.id,
        BytesIO(b"x"),
        original_filename="../../private/name.png",
        kind=MediaKind.IMAGE,
    )

    assert asset.original_filename == "name.png"


def test_duplicate_project_copies_media_and_remaps_timeline_assets(library):
    from core.models import Clip, Project, Timeline, Track, TrackKind

    database, media = library
    project = Project(title="Original")
    database.save_project(project)
    asset = media.add_media(
        project.id,
        BytesIO(b"original-video"),
        original_filename="scene.mp4",
        kind=MediaKind.VIDEO,
    )
    timeline = Timeline(
        project_id=project.id,
        tracks=[
            Track(
                name="Video",
                kind=TrackKind.VIDEO,
                clips=[
                    Clip(
                        asset_id=asset.id,
                        timeline_start=0,
                        source_in=0,
                        source_out=4,
                    )
                ],
            )
        ],
    )
    database.save_timeline(timeline)

    duplicate = media.duplicate_project(project.id)

    assert duplicate.title == "Original copy"
    copied_assets = media.list_media(duplicate.id)
    assert len(copied_assets) == 1
    copied_asset = copied_assets[0]
    assert copied_asset.id != asset.id
    assert copied_asset.storage_key != asset.storage_key
    assert (media.storage.root / copied_asset.storage_key).read_bytes() == b"original-video"

    copied_timeline = database.get_timeline(duplicate.id)
    assert copied_timeline is not None
    copied_clip = copied_timeline.tracks[0].clips[0]
    assert copied_clip.asset_id == copied_asset.id
    assert copied_clip.asset_id != asset.id
    revisions = database.list_revisions(duplicate.id)
    assert len(revisions) == 1
    assert revisions[0].note == "Duplicated from Original"


def test_duplicate_project_rejects_missing_source(library):
    from uuid import uuid4

    _, media = library
    with pytest.raises(ValueError, match="active source project"):
        media.duplicate_project(uuid4())


def test_duplicate_project_cleans_copied_files_if_bundle_save_fails(library, monkeypatch):
    from core.models import Project

    database, media = library
    project = Project(title="Original")
    database.save_project(project)
    asset = media.add_media(
        project.id,
        BytesIO(b"video"),
        original_filename="scene.mp4",
        kind=MediaKind.VIDEO,
    )

    def fail_bundle(*args, **kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(database, "save_project_bundle", fail_bundle)
    with pytest.raises(RuntimeError, match="database unavailable"):
        media.duplicate_project(project.id)

    assert len(media.list_media(project.id)) == 1
    copied_files = list((media.storage.root / "projects").glob("*/media/*"))
    assert len(copied_files) == 1
    assert copied_files[0].name == asset.storage_key.split("/")[-1]


def test_add_media_normalizes_windows_client_path(library):
    from core.models import Project

    database, media = library
    project = Project(title="Windows filename")
    database.save_project(project)
    asset = media.add_media(
        project.id,
        BytesIO(b"x"),
        original_filename=r"C:\\private\\folder\\image.png",
        kind=MediaKind.IMAGE,
    )
    assert asset.original_filename == "image.png"


def test_add_media_file_adopts_downloaded_upload(library, tmp_path):
    from core.models import Project

    database, media = library
    project = Project(title="Adopt upload")
    database.save_project(project)
    temporary = tmp_path / "telegram-download.mp4"
    temporary.write_bytes(b"video-data")

    asset = media.add_media_file(
        project.id,
        temporary,
        original_filename="video.mp4",
        kind=MediaKind.VIDEO,
        mime_type="video/mp4",
    )

    assert not temporary.exists()
    assert (media.storage.root / asset.storage_key).read_bytes() == b"video-data"
    assert media.list_media(project.id) == [asset]
