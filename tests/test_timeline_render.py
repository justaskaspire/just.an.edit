import shutil
import subprocess
from io import BytesIO
from uuid import uuid4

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


def test_real_ffmpeg_composites_image_track_over_video(workspace):
    ffmpeg_path, ffprobe_path = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg_path or not ffprobe_path:
        pytest.skip("FFmpeg/FFprobe are not installed in this test environment")

    root, database, storage, _, project, library, _ = workspace
    video_path = root / "image-base.mp4"
    image_path = root / "overlay.png"
    subprocess.run(
        [ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "color=c=red:s=160x90:r=15:d=1",
         "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video_path)],
        check=True, capture_output=True, text=True, timeout=30,
    )
    subprocess.run(
        [ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "color=c=blue:s=160x90",
         "-frames:v", "1", str(image_path)],
        check=True, capture_output=True, text=True, timeout=30,
    )
    video = library.add_media_file(
        project.id, video_path, original_filename="base.mp4",
        kind=MediaKind.VIDEO, mime_type="video/mp4",
    )
    image = library.add_media_file(
        project.id, image_path, original_filename="overlay.png",
        kind=MediaKind.IMAGE, mime_type="image/png",
    )

    editor = TimelineEditor(database)
    video_track = editor.create_track(project.id, TrackKind.VIDEO, "Base video")
    image_track = editor.create_track(project.id, TrackKind.IMAGE, "Image overlay")
    editor.add_clip(
        project.id, video.id, video_track.id,
        timeline_start=0, source_in=0, source_out=1,
    )
    editor.add_clip(
        project.id, image.id, image_track.id,
        timeline_start=0.3, source_in=0, source_out=0.5,
    )

    renderer = ProjectRenderService(
        database, storage, root / "renders",
        FFmpeg(ffmpeg_path, ffprobe_path, timeout_seconds=60),
    )
    job, output = renderer.render_project(project, [video, image])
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

    before = center_pixel(0.1)
    during = center_pixel(0.5)
    after = center_pixel(0.9)
    assert job.status == "succeeded"
    assert before[0] > 150 and before[2] < 100
    assert during[2] > 150 and during[0] < 100
    assert after[0] > 150 and after[2] < 100


def test_real_ffmpeg_mixes_source_and_dedicated_audio_tracks(workspace):
    import json

    ffmpeg_path, ffprobe_path = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg_path or not ffprobe_path:
        pytest.skip("FFmpeg/FFprobe are not installed in this test environment")

    root, database, storage, _, project, library, _ = workspace
    video_path = root / "video-with-audio.mp4"
    music_path = root / "music.wav"
    subprocess.run(
        [ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "color=c=red:s=160x90:r=15:d=3",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=3",
         "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", str(video_path)],
        check=True, capture_output=True, text=True, timeout=30,
    )
    subprocess.run(
        [ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=44100:duration=3",
         str(music_path)],
        check=True, capture_output=True, text=True, timeout=30,
    )
    video_asset = library.add_media_file(
        project.id, video_path, original_filename="video-with-audio.mp4",
        kind=MediaKind.VIDEO, mime_type="video/mp4",
    )
    audio_asset = library.add_media_file(
        project.id, music_path, original_filename="music.wav",
        kind=MediaKind.AUDIO, mime_type="audio/wav",
    )
    editor = TimelineEditor(database)
    video_track = editor.create_track(project.id, TrackKind.VIDEO, "Video")
    audio_track = editor.create_track(project.id, TrackKind.AUDIO, "Music")
    editor.add_clip(
        project.id, video_asset.id, video_track.id,
        timeline_start=0, source_in=0, source_out=3,
    )
    music_clip = editor.add_clip(
        project.id, audio_asset.id, audio_track.id,
        timeline_start=0.5, source_in=0, source_out=2.5,
    )
    editor.set_clip_audio(
        project.id, music_clip.id,
        audio_volume=0.35,
        audio_fade_in_seconds=0.25,
        audio_fade_out_seconds=0.25,
    )

    renderer = ProjectRenderService(
        database, storage, root / "renders",
        FFmpeg(ffmpeg_path, ffprobe_path, timeout_seconds=90),
    )
    job, output = renderer.render_project(project, [video_asset, audio_asset])
    probe = subprocess.run(
        [ffprobe_path, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(output)],
        check=True, capture_output=True, text=True, timeout=30,
    )
    payload = json.loads(probe.stdout)
    streams = payload["streams"]
    assert job.status == "succeeded"
    assert any(stream.get("codec_type") == "video" for stream in streams)
    assert any(stream.get("codec_type") == "audio" for stream in streams)
    assert float(payload["format"]["duration"]) == pytest.approx(3.0, abs=0.2)



def test_real_ffmpeg_burns_timed_captions_into_timeline_video(workspace):
    ffmpeg_path, ffprobe_path = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg_path or not ffprobe_path:
        pytest.skip("FFmpeg/FFprobe are not installed in this test environment")
    filters = subprocess.run(
        [ffmpeg_path, "-hide_banner", "-filters"],
        check=True, capture_output=True, text=True, timeout=20,
    ).stdout
    if " ass " not in filters:
        pytest.skip("This FFmpeg build does not include the ASS/libass filter")

    from editor.timeline_render import TimelineRenderService

    root, database, storage, _, project, library, _ = workspace
    source = root / "caption-source.mp4"
    subprocess.run(
        [ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=15:d=2",
         "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source)],
        check=True, capture_output=True, text=True, timeout=30,
    )
    asset = library.add_media_file(
        project.id, source, original_filename="caption-source.mp4",
        kind=MediaKind.VIDEO, mime_type="video/mp4",
    )
    editor = TimelineEditor(database)
    track = editor.create_track(project.id, TrackKind.VIDEO, "Main")
    editor.add_clip(
        project.id, asset.id, track.id,
        timeline_start=0, source_in=0, source_out=2,
    )
    editor.add_caption(
        project.id,
        text="Caption render test",
        start_seconds=0.25,
        end_seconds=1.75,
        position="bottom",
        font_size=30,
        text_color="#FFFFFF",
        background_color="#000000",
    )

    renderer = TimelineRenderService(
        database, storage, root / "timeline-renders",
        FFmpeg(ffmpeg_path, ffprobe_path, timeout_seconds=60),
    )
    job, output = renderer.render_project(
        project, database.get_timeline(project.id), [asset]
    )
    info = FFmpeg(ffmpeg_path, ffprobe_path).probe(output)

    assert job.status == "succeeded"
    assert info.duration_seconds == pytest.approx(2.0, abs=0.15)
    assert output.is_file()
    assert not output.with_suffix(".captions.ass").exists()



def test_ass_caption_writer_applies_real_background_boxes_and_escapes_text(tmp_path):
    from core.models import Caption, Timeline
    from editor.timeline_render import TimelineRenderService

    timeline = Timeline(
        project_id=uuid4(),
        duration_seconds=5,
        captions=[
            Caption(
                text="Hello {world},\nagain",
                start_seconds=0.5,
                end_seconds=2.5,
                position="top",
                text_color="#ABCDEF",
                background_color="#123456",
            ),
            Caption(
                text="No background",
                start_seconds=2.5,
                end_seconds=4.5,
                background_color=None,
            ),
        ],
    )
    destination = tmp_path / "captions.ass"
    TimelineRenderService._write_ass_captions(timeline, destination)
    content = destination.read_text(encoding="utf-8")

    assert "Style: Box,DejaVu Sans" in content
    assert ",3,8,0,2,40,40,36,1" in content
    assert "Dialogue: 0,0:00:00.50,0:00:02.50,Box," in content
    assert r"\4c&H00563412&" in content
    assert r"Hello \{world\},\Nagain" in content
    assert "Dialogue: 0,0:00:02.50,0:00:04.50,Default," in content



def test_project_renderer_uses_timeline_when_image_only_clips_exist(workspace):
    root, database, storage, _, project, library, _ = workspace
    image = library.add_media(
        project.id, BytesIO(b"image-bytes"),
        original_filename="still.png", kind=MediaKind.IMAGE,
    )
    editor = TimelineEditor(database)
    track = editor.create_track(project.id, TrackKind.IMAGE, "Still images")
    clip = editor.add_clip(
        project.id, image.id, track.id,
        timeline_start=0, source_in=0, source_out=1.5,
    )
    renderer = ProjectRenderService(database, storage, root / "renders", FakeFFmpeg())

    job, output = renderer.render_project(project, [image])

    assert output.read_bytes() == b"timeline-render"
    assert job.status == "succeeded"
    assert job.progress_percent == 100
    assert clip.id
