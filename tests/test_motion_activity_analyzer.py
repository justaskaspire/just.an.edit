from subprocess import CompletedProcess, TimeoutExpired
from unittest.mock import patch

import pytest

from ai.motion_activity_analyzer import MotionActivityAnalyzer, MotionAnalysisError


def _metadata_block(index, timestamp, value):
    return (
        f"frame:{index} pts:{index} pts_time:{timestamp}\n"
        f"lavfi.signalstats.YAVG={value}\n"
    )


def test_motion_analyzer_aggregates_frame_difference_per_scene(tmp_path):
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"placeholder")
    stderr = (
        _metadata_block(0, "0.0", "1.0")
        + _metadata_block(1, "0.5", "10.0")
        + _metadata_block(2, "1.0", "30.0")
        + _metadata_block(3, "1.5", "40.0")
    )
    with patch(
        "ai.motion_activity_analyzer.subprocess.run",
        return_value=CompletedProcess([], 0, "", stderr),
    ) as run:
        result = MotionActivityAnalyzer().analyze_scenes(
            media,
            [
                type("Scene", (), {"start_seconds": 0, "end_seconds": 1})(),
                type("Scene", (), {"start_seconds": 1, "end_seconds": 2})(),
            ],
        )
    assert len(result) == 2
    assert result[0].sample_count == 2
    assert result[0].mean_activity == pytest.approx((1 / 255 + 10 / 255) / 2, abs=0.0001)
    assert result[1].level == "high"
    command = run.call_args.args[0]
    assert "tblend=all_mode=difference" in command[command.index("-vf") + 1]
    assert run.call_args.kwargs["timeout"] == 20


def test_motion_analyzer_skips_invalid_measurements(tmp_path):
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"x")
    stderr = (
        _metadata_block(0, "nan", "20")
        + _metadata_block(1, "0.5", "inf")
        + _metadata_block(2, "1.0", "12")
    )
    with patch(
        "ai.motion_activity_analyzer.subprocess.run",
        return_value=CompletedProcess([], 0, "", stderr),
    ):
        result = MotionActivityAnalyzer().analyze_scenes(
            media, [type("Scene", (), {"start_seconds": 0, "end_seconds": 2})()]
        )
    assert len(result) == 1
    assert result[0].sample_count == 1


def test_motion_analyzer_rejects_missing_or_symlink_media(tmp_path):
    analyzer = MotionActivityAnalyzer()
    with pytest.raises(MotionAnalysisError, match="missing"):
        analyzer.analyze_scenes(tmp_path / "missing.mp4", [])
    target = tmp_path / "target.mp4"
    target.write_bytes(b"x")
    link = tmp_path / "link.mp4"
    link.symlink_to(target)
    with pytest.raises(MotionAnalysisError, match="regular file"):
        analyzer.analyze_scenes(link, [type("Scene", (), {"start_seconds": 0, "end_seconds": 1})()])


def test_motion_analyzer_reports_timeout(tmp_path):
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"x")
    with patch(
        "ai.motion_activity_analyzer.subprocess.run",
        side_effect=TimeoutExpired("ffmpeg", 1),
    ):
        with pytest.raises(MotionAnalysisError, match="time limit"):
            MotionActivityAnalyzer().analyze_scenes(
                media, [type("Scene", (), {"start_seconds": 0, "end_seconds": 1})()]
            )


def test_motion_analyzer_reports_ffmpeg_failure(tmp_path):
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"x")
    with patch(
        "ai.motion_activity_analyzer.subprocess.run",
        return_value=CompletedProcess([], 1, "", "decode failed"),
    ):
        with pytest.raises(MotionAnalysisError, match="failed"):
            MotionActivityAnalyzer().analyze_scenes(
                media, [type("Scene", (), {"start_seconds": 0, "end_seconds": 1})()]
            )


def test_motion_analyzer_validates_configuration():
    with pytest.raises(ValueError):
        MotionActivityAnalyzer(sample_rate=0)
    with pytest.raises(ValueError):
        MotionActivityAnalyzer(timeout_seconds=0)
    with pytest.raises(ValueError):
        MotionActivityAnalyzer(timeout_seconds=float("nan"))
