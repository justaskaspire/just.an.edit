import shutil
import subprocess
from io import BytesIO

import pytest

from core.database import Database
from core.models import MediaKind, TrackKind
from core.services.media_library import MediaLibrary
from core.services.media_storage import MediaStorage
from core.services.project_manager import ProjectManager
from core.services.timeline_editor import TimelineEditor
from editor.ffmpeg import FFmpeg, VideoInfo
from editor.project_renderer import ProjectRenderService


class FakeFFmpeg:
    ffmpeg_path = "ffmpeg"
    ffprobe_path = "ffprobe"
    timeout_seconds = 10

    def probe(self, path):
        return VideoInfo(2.0, 160, 90, 15.0, "h264", None, False)

    def render_video_sequence(self, sources, output, **kwargs):
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"legacy-render")

    def _run(self, args, *, timeout):
        output = __import__("pathlib").Path(args[-1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"timeline-render")
        return subprocess.CompletedProcess(args, 0, "", "")


@pytest.fixture
def workspace(tmp_path):
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    storage = MediaStorage(tmp_path / "media")
    manager = ProjectManager(database)
    project = manager.create_project("Timeline render")
    library = MediaLibrary(database, storage)
    asset = library.add_media(
        project.id, BytesIO(b"video-bytes"),
        original_filename="clip.mp4", kind=MediaKind.VIDEO,
    )
    yield tmp_path, database, storage, manager, project, library, asset
    database.close()


def test_project_renderer_uses_legacy_path_when_timeline_has_no_clips(workspace):
    root, database, storage, _, project, _, asset = workspace
    renderer = ProjectRenderService(database, storage, root / "renders", FakeFFmpeg())

    job, output = renderer.render_project(project, [asset])

    assert output.read_bytes() == b"legacy-render"
    assert job.status == "succeeded"


def test_project_renderer_uses_timeline_when_video_clips_exist(workspace):
    root, database, storage, _, project, _, asset = workspace
    editor = TimelineEditor(database)
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    clip = editor.add_clip(
        project.id, asset.id, track.id,
        timeline_start=1.0, source_in=0.25, source_out=1.25,
    )
    renderer = ProjectRenderService(database, storage, root / "renders", FakeFFmpeg())

    job, output = renderer.render_project(project, [asset])

    assert output.read_bytes() == b"timeline-render"
    assert job.status == "succeeded"
    assert job.progress_percent == 100
    assert clip.id


def test_timeline_renderer_rejects_unsupported_transition(workspace):
    from core.models import TransitionKind
    from editor.timeline_render import TimelineRenderService
    from editor.ffmpeg import EditingEngineError

    root, database, storage, _, project, _, asset = workspace
    editor = TimelineEditor(database)
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    first = editor.add_clip(
        project.id, asset.id, track.id,
        timeline_start=0, source_in=0, source_out=1,
    )
    second = editor.add_clip(
        project.id, asset.id, track.id,
        timeline_start=0.5, source_in=1, source_out=1.5,
    )
    editor.add_transition(
        project.id, first.id, second.id,
        kind=TransitionKind.WIPE, duration_seconds=0.5,
    )
    timeline = database.get_timeline(project.id)
    renderer = TimelineRenderService(database, storage, root / "renders", FakeFFmpeg())

    with pytest.raises(EditingEngineError, match="not supported yet: wipe"):
        renderer.render_project(project, timeline, [asset])


def test_real_ffmpeg_renders_timeline_positions_and_trims(workspace):
    ffmpeg_path, ffprobe_path = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg_path or not ffprobe_path:
        pytest.skip("FFmpeg/FFprobe are not installed in this test environment")

    root, database, storage, _, project, library, _ = workspace
    generated = root / "generated.mp4"
    subprocess.run(
        [ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "color=c=red:s=160x90:r=15:d=2",
         "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(generated)],
        check=True, capture_output=True, text=True, timeout=30,
    )
    asset = library.add_media_file(
        project.id, generated, original_filename="generated.mp4",
        kind=MediaKind.VIDEO, mime_type="video/mp4",
    )
    editor = TimelineEditor(database)
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    editor.add_clip(
        project.id, asset.id, track.id,
        timeline_start=0, source_in=0.2, source_out=0.8,
    )
    editor.add_clip(
        project.id, asset.id, track.id,
        timeline_start=1.5, source_in=1.0, source_out=1.6,
    )

    renderer = ProjectRenderService(
        database, storage, root / "renders",
        FFmpeg(ffmpeg_path, ffprobe_path, timeout_seconds=60),
    )
    job, output = renderer.render_project(project, [asset])
    info = FFmpeg(ffmpeg_path, ffprobe_path).probe(output)

    assert job.status == "succeeded"
    assert info.width == 1280
    assert info.height == 720
    assert info.duration_seconds == pytest.approx(2.1, abs=0.15)

    def center_pixel(timestamp):
        frame = subprocess.run(
            [ffmpeg_path, "-hide_banner", "-loglevel", "error", "-ss",
             str(timestamp), "-i", str(output), "-frames:v", "1",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            check=True, capture_output=True, timeout=30,
        ).stdout
        center = ((info.height // 2) * info.width + info.width // 2) * 3
        return tuple(frame[center:center + 3])

    first_clip_pixel = center_pixel(0.1)
    gap_pixel = center_pixel(1.0)
    second_clip_pixel = center_pixel(1.7)
    assert first_clip_pixel[0] > 150 and first_clip_pixel[1] < 100
    assert max(gap_pixel) < 40
    assert second_clip_pixel[0] > 150 and second_clip_pixel[1] < 100



def test_real_ffmpeg_composites_multiple_video_tracks_in_track_order(workspace):
    ffmpeg_path, ffprobe_path = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg_path or not ffprobe_path:
        pytest.skip("FFmpeg/FFprobe are not installed in this test environment")

    root, database, storage, _, project, library, _ = workspace
    generated = {}
    for color in ("red", "blue"):
        path = root / f"{color}.mp4"
        subprocess.run(
            [ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
             "-f", "lavfi", "-i", f"color=c={color}:s=160x90:r=15:d=1.5",
             "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
            check=True, capture_output=True, text=True, timeout=30,
        )
        generated[color] = library.add_media_file(
            project.id, path, original_filename=f"{color}.mp4",
            kind=MediaKind.VIDEO, mime_type="video/mp4",
        )

    editor = TimelineEditor(database)
    base_track = editor.create_track(project.id, TrackKind.VIDEO, "Base")
    overlay_track = editor.create_track(project.id, TrackKind.VIDEO, "Overlay")
    editor.add_clip(
        project.id, generated["red"].id, base_track.id,
        timeline_start=0, source_in=0, source_out=1.2,
    )
    editor.add_clip(
        project.id, generated["blue"].id, overlay_track.id,
        timeline_start=0.3, source_in=0, source_out=0.7,
    )

    renderer = ProjectRenderService(
        database, storage, root / "renders",
        FFmpeg(ffmpeg_path, ffprobe_path, timeout_seconds=60),
    )
    job, output = renderer.render_project(project, list(generated.values()))
    info = FFmpeg(ffmpeg_path, ffprobe_path).probe(output)

    def center_pixel(timestamp):
        frame = subprocess.run(
            [ffmpeg_path, "-hide_banner", "-loglevel", "error", "-ss",
             str(timestamp), "-i", str(output), "-frames:v", "1",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            check=True, capture_output=True, timeout=30,
        ).stdout
        center = ((info.height // 2) * info.width + info.width // 2) * 3
        return tuple(frame[center:center + 3])

    before_overlay = center_pixel(0.1)
    during_overlay = center_pixel(0.5)
    after_overlay = center_pixel(1.1)
    assert job.status == "succeeded"
    assert before_overlay[0] > 150 and before_overlay[2] < 100
    assert during_overlay[2] > 150 and during_overlay[0] < 100
    assert after_overlay[0] > 150 and after_overlay[2] < 100


def test_real_ffmpeg_renders_dissolve_between_overlapping_clips(workspace):
    from core.models import TransitionKind

    ffmpeg_path, ffprobe_path = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg_path or not ffprobe_path:
        pytest.skip("FFmpeg/FFprobe are not installed in this test environment")

    root, database, storage, _, project, library, _ = workspace
    generated = {}
    for color in ("red", "blue"):
        path = root / f"dissolve-{color}.mp4"
        subprocess.run(
            [ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
             "-f", "lavfi", "-i", f"color=c={color}:s=160x90:r=30:d=1.2",
             "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
            check=True, capture_output=True, text=True, timeout=30,
        )
        generated[color] = library.add_media_file(
            project.id, path, original_filename=f"dissolve-{color}.mp4",
            kind=MediaKind.VIDEO, mime_type="video/mp4",
        )

    editor = TimelineEditor(database)
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    outgoing = editor.add_clip(
        project.id, generated["red"].id, track.id,
        timeline_start=0, source_in=0, source_out=1.0,
    )
    incoming = editor.add_clip(
        project.id, generated["blue"].id, track.id,
        timeline_start=0.7, source_in=0, source_out=0.6,
    )
    editor.add_transition(
        project.id, outgoing.id, incoming.id,
        kind=TransitionKind.DISSOLVE, duration_seconds=0.3,
    )

    renderer = ProjectRenderService(
        database, storage, root / "renders",
        FFmpeg(ffmpeg_path, ffprobe_path, timeout_seconds=60),
    )
    job, output = renderer.render_project(project, list(generated.values()))
    info = FFmpeg(ffmpeg_path, ffprobe_path).probe(output)

    def center_pixel(timestamp):
        frame = subprocess.run(
            [ffmpeg_path, "-hide_banner", "-loglevel", "error", "-ss",
             str(timestamp), "-i", str(output), "-frames:v", "1",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            check=True, capture_output=True, timeout=30,
        ).stdout
        center = ((info.height // 2) * info.width + info.width // 2) * 3
        return tuple(frame[center:center + 3])

    before = center_pixel(0.65)
    middle = center_pixel(0.84)
    after = center_pixel(1.05)
    assert job.status == "succeeded"
    assert before[0] > 150 and before[2] < 100
    assert middle[0] > 70 and middle[2] > 70
    assert after[2] > 150 and after[0] < 100
