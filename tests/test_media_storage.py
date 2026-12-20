from io import BytesIO
from uuid import uuid4

import pytest

from core.services.media_storage import MediaStorage, MediaStorageError


def test_save_stream_writes_bytes_and_returns_relative_key(tmp_path):
    project_id = uuid4()
    storage = MediaStorage(tmp_path / "media")

    key, size = storage.save_stream(
        project_id,
        BytesIO(b"video-data"),
        original_filename="holiday.MP4",
        chunk_size=3,
    )

    path = storage.resolve(key)
    assert key.startswith(f"projects/{project_id}/media/")
    assert path.suffix == ".mp4"
    assert path.read_bytes() == b"video-data"
    assert size == 10


def test_rejects_upload_over_limit_and_removes_partial_file(tmp_path):
    storage = MediaStorage(tmp_path / "media", max_bytes=4)

    with pytest.raises(MediaStorageError, match="exceeds"):
        storage.save_stream(uuid4(), BytesIO(b"12345"), original_filename="clip.mp4")

    assert not list((tmp_path / "media").rglob("*.part"))


@pytest.mark.parametrize("key", ["../outside.txt", "/tmp/outside.txt", ""])
def test_rejects_unsafe_storage_keys(tmp_path, key):
    storage = MediaStorage(tmp_path / "media")

    with pytest.raises(MediaStorageError):
        storage.resolve(key)


def test_delete_is_safe_and_reports_missing_files(tmp_path):
    storage = MediaStorage(tmp_path / "media")
    key, _ = storage.save_stream(uuid4(), BytesIO(b"x"), original_filename="x.jpg")

    assert storage.delete(key) is True
    assert storage.delete(key) is False
