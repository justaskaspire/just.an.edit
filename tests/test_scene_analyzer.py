from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from unittest.mock import patch

import pytest

from ai.scene_analyzer import SceneAnalysisError, SceneAnalyzer


def test_scene_analyzer_parses_ordered_positive_timestamps(tmp_path):
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"placeholder")
    stderr = "pts_time:0.000 pts_time:1.250 pts_time:1.250 pts_time:4.500"
    completed = CompletedProcess([], 0, "", stderr)
    with patch("ai.scene_analyzer.subprocess.run", return_value=completed) as run:
        result = SceneAnalyzer().analyze(media)
    assert [item.timestamp_seconds for item in result] == [1.25, 4.5]
    assert run.call_args.kwargs["timeout"] == 90
    assert "-vf" in run.call_args.args[0]


def test_scene_analyzer_caps_number_of_boundaries(tmp_path):
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"x")
    completed = CompletedProcess([], 0, "", "pts_time:1.0 pts_time:2.0 pts_time:3.0")
    with patch("ai.scene_analyzer.subprocess.run", return_value=completed):
        result = SceneAnalyzer(max_boundaries=2).analyze(media)
    assert len(result) == 2


def test_scene_analyzer_rejects_missing_file(tmp_path):
    with pytest.raises(SceneAnalysisError, match="does not exist"):
        SceneAnalyzer().analyze(tmp_path / "missing.mp4")


def test_scene_analyzer_reports_ffmpeg_failure(tmp_path):
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"x")
    completed = CompletedProcess([], 1, "", "Invalid data found")
    with patch("ai.scene_analyzer.subprocess.run", return_value=completed):
        with pytest.raises(SceneAnalysisError, match="failed"):
            SceneAnalyzer().analyze(media)


def test_scene_analyzer_reports_timeout(tmp_path):
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"x")
    with patch("ai.scene_analyzer.subprocess.run", side_effect=TimeoutExpired("ffmpeg", 1)):
        with pytest.raises(SceneAnalysisError, match="time limit"):
            SceneAnalyzer().analyze(media)


def test_scene_analyzer_validates_configuration():
    with pytest.raises(ValueError):
        SceneAnalyzer(threshold=1.5)
    with pytest.raises(ValueError):
        SceneAnalyzer(timeout_seconds=0)
    with pytest.raises(ValueError):
        SceneAnalyzer(threshold=float("nan"))
    with pytest.raises(ValueError):
        SceneAnalyzer(timeout_seconds=float("nan"))


def test_scene_analyzer_ignores_non_finite_timestamp(tmp_path):
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"x")
    completed = CompletedProcess([], 0, "", "pts_time:1.0 pts_time:" + "9" * 400)
    with patch("ai.scene_analyzer.subprocess.run", return_value=completed):
        result = SceneAnalyzer().analyze(media)
    assert [item.timestamp_seconds for item in result] == [1.0]
