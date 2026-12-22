import json
import shutil
import subprocess
from pathlib import Path

import pytest

from editor.ffmpeg import EditingEngineError, FFmpeg


def test_parse_rate():
    assert FFmpeg._parse_rate("30000/1001") == pytest.approx(29.97002997)
    assert FFmpeg._parse_rate("0/0") == 0


def test_probe_parses_video_and_audio_streams(tmp_path, monkeypatch):
    source = tmp_path / "clip.mp4"
    source.write_bytes(b"fake")
    payload = {
        "format": {"duration": "4.5"},
        "streams": [
            {"codec_type": "video", "codec_name": "h264", "width": 1920,
             "height": 1080, "avg_frame_rate": "30/1"},
            {"codec_type": "audio", "codec_name": "aac"},
        ],
    }
    monkeypatch.setattr("editor.ffmpeg.FFmpeg._run",
        lambda *args, **kwargs: type("Result", (), {"stdout": json.dumps(payload)})())
    engine = FFmpeg(ffprobe_path="ffprobe")
    info = engine.probe(source)
    assert info.duration_seconds == 4.5
    assert (info.width, info.height, info.frame_rate) == (1920, 1080, 30)
    assert info.has_audio is True
    assert info.audio_codec == "aac"


def test_probe_rejects_missing_file():
    with pytest.raises(EditingEngineError, match="does not exist"):
        FFmpeg(ffprobe_path="ffprobe").probe("/missing/video.mp4")


def test_render_rejects_empty_source_list():
    with pytest.raises(EditingEngineError, match="no video clips"):
        FFmpeg(ffmpeg_path="ffmpeg").render_video_sequence([], Path("out.mp4"))


def test_render_rejects_unsupported_encoding_preset(tmp_path):
    source = tmp_path / "input.mp4"
    source.write_bytes(b"x")
    with pytest.raises(EditingEngineError, match="Unsupported encoding preset"):
        FFmpeg(ffmpeg_path="ffmpeg").render_video_sequence(
            [(source, 0, 1)], tmp_path / "out.mp4", preset="ultra-secret"
        )


def test_real_ffmpeg_renders_and_reprobes_two_clips(tmp_path):
    ffmpeg_path, ffprobe_path = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg_path or not ffprobe_path:
        pytest.skip("FFmpeg/FFprobe are not installed in this test environment")
    clips = [tmp_path / "one.mp4", tmp_path / "two.mp4"]
    for path, color in zip(clips, ("red", "blue")):
        subprocess.run(
            [ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
             "-f", "lavfi", "-i", f"color=c={color}:s=160x90:d=0.4",
             "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
            check=True, capture_output=True, text=True, timeout=30,
        )
    engine = FFmpeg(ffmpeg_path, ffprobe_path, timeout_seconds=60)
    output = tmp_path / "joined.mp4"
    engine.render_video_sequence(
        [(clips[0], 0, 0.4), (clips[1], 0, 0.4)],
        output, width=160, height=90, fps=15, crf=35,
    )
    info = engine.probe(output)
    assert info.width == 160
    assert info.height == 90
    assert info.duration_seconds >= 0.7



def test_diagnostics_require_ffmpeg_ffprobe_and_libx264(monkeypatch):
    def fake_run(_self, args, *, timeout):
        executable = args[0]
        if args[1] == "-version":
            name = "ffmpeg" if executable == "ffmpeg" else "ffprobe"
            return type("Result", (), {"stdout": name + " version 7.0"})()
        return type("Result", (), {
            "stdout": "Encoders:\n V....D libx264 libx264 H.264 encoder\n"
        })()

    monkeypatch.setattr("editor.ffmpeg.FFmpeg._run", fake_run)
    result = FFmpeg("ffmpeg", "ffprobe").diagnostics()
    assert result["ffmpeg_found"] is True
    assert result["ffprobe_found"] is True
    assert result["libx264_found"] is True
    assert result["ready"] is True


def test_diagnostics_reports_missing_libx264(monkeypatch):
    def fake_run(_self, args, *, timeout):
        return type("Result", (), {"stdout": "ffmpeg version 7.0\nEncoders:\n V....D h264 H.264 encoder"})()

    monkeypatch.setattr("editor.ffmpeg.FFmpeg._run", fake_run)
    result = FFmpeg("ffmpeg", "ffprobe").diagnostics()
    assert result["ffmpeg_found"] is True
    assert result["ffprobe_found"] is True
    assert result["libx264_found"] is False
    assert result["ready"] is False
