from pathlib import Path
from types import SimpleNamespace

import pytest

from ai.render_quality import RenderQualityInspector


class FakeFFmpeg:
    def __init__(self, info):
        self.info = info
        self.probed_path = None

    def probe(self, path):
        self.probed_path = Path(path)
        return self.info


def make_info(**overrides):
    values = {
        "duration_seconds": 12.0,
        "width": 1280,
        "height": 720,
        "frame_rate": 30.0,
        "video_codec": "h264",
        "has_audio": True,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_inspector_checks_the_actual_rendered_file_and_passes_matching_output(tmp_path):
    output = tmp_path / "render.mp4"
    output.write_bytes(b"rendered")
    ffmpeg = FakeFFmpeg(make_info())

    report = RenderQualityInspector(ffmpeg).inspect(
        output,
        expected_duration_seconds=12.0,
        expected_audio=True,
    )

    assert ffmpeg.probed_path == output
    assert report.passed
    assert report.summary.startswith("PASS")
    assert "1280×720" in report.summary


def test_inspector_warns_when_rendered_duration_drifts_from_timeline(tmp_path):
    output = tmp_path / "render.mp4"
    output.write_bytes(b"rendered")
    inspector = RenderQualityInspector(FakeFFmpeg(make_info(duration_seconds=15.0)))

    report = inspector.inspect(output, expected_duration_seconds=12.0)

    assert not report.passed
    assert any("duration differs" in warning for warning in report.warnings)


def test_inspector_warns_when_planned_audio_is_missing_from_render(tmp_path):
    output = tmp_path / "render.mp4"
    output.write_bytes(b"rendered")
    inspector = RenderQualityInspector(FakeFFmpeg(make_info(has_audio=False)))

    report = inspector.inspect(
        output,
        expected_duration_seconds=12.0,
        expected_audio=True,
    )

    assert not report.passed
    assert any("no audio stream" in warning for warning in report.warnings)


def test_inspector_rejects_missing_or_empty_output(tmp_path):
    output = tmp_path / "empty.mp4"
    output.touch()
    inspector = RenderQualityInspector(FakeFFmpeg(make_info()))

    with pytest.raises(ValueError, match="missing or empty"):
        inspector.inspect(output, expected_duration_seconds=12.0)


def test_inspector_rejects_invalid_expected_duration(tmp_path):
    output = tmp_path / "render.mp4"
    output.write_bytes(b"rendered")
    inspector = RenderQualityInspector(FakeFFmpeg(make_info()))

    with pytest.raises(ValueError, match="finite and positive"):
        inspector.inspect(output, expected_duration_seconds=float("nan"))
