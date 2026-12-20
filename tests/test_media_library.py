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
