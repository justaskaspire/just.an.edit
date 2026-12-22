from io import BytesIO

import pytest

from core.database import Database
from core.models import MediaKind, RenderStatus
from core.services.media_library import MediaLibrary
from core.services.media_storage import MediaStorage
from core.services.project_manager import ProjectManager
from editor.ffmpeg import EditingEngineError, RenderService, VideoInfo


class FakeFFmpeg:
    available = True

    def __init__(self, fail=False):
        self.fail = fail

    def probe(self, path):
        return VideoInfo(2.0, 640, 360, 30.0, "h264", None, False)

    def render_video_sequence(self, sources, output, **kwargs):
        if self.fail:
            raise EditingEngineError("simulated render failure")
        assert len(sources) == 1
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"rendered-mp4")


@pytest.fixture
def project_workspace(tmp_path):
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    storage = MediaStorage(tmp_path / "media")
    manager = ProjectManager(database)
    project = manager.create_project("Test edit")
    library = MediaLibrary(database, storage)
    asset = library.add_media(
        project.id, BytesIO(b"source-video"),
        original_filename="clip.mp4", kind=MediaKind.VIDEO,
    )
    yield tmp_path, database, storage, project, asset
    database.close()


def test_render_service_persists_successful_job_and_output(project_workspace):
    root, database, storage, project, asset = project_workspace
    service = RenderService(database, storage, root / "rendered", FakeFFmpeg())

    job, output = service.render_project(project, [asset])

    assert output.read_bytes() == b"rendered-mp4"
    assert job.status == RenderStatus.SUCCEEDED
    assert job.progress_percent == 100
    assert job.started_at is not None and job.finished_at is not None
    assert database.get_render_job(job.id).status == RenderStatus.SUCCEEDED


def test_render_service_persists_failed_job_and_cleans_output(project_workspace):
    root, database, storage, project, asset = project_workspace
    service = RenderService(database, storage, root / "rendered", FakeFFmpeg(fail=True))

    with pytest.raises(EditingEngineError, match="simulated"):
        service.render_project(project, [asset])

    jobs = database.list_render_jobs(project.id)
    assert jobs[-1].status == RenderStatus.FAILED
    assert jobs[-1].error_message == "simulated render failure"
    assert not list((root / "rendered").rglob("*.mp4"))


def test_render_service_rejects_archived_project(project_workspace):
    root, database, storage, project, asset = project_workspace
    project.status = "archived"
    service = RenderService(database, storage, root / "rendered", FakeFFmpeg())

    with pytest.raises(EditingEngineError, match="Archived"):
        service.render_project(project, [asset])
