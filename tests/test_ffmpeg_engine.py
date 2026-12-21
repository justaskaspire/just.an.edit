import json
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
