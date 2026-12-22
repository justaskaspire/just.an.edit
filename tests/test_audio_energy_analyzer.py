import math
import struct
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from unittest.mock import patch

import pytest

from ai.audio_energy_analyzer import AudioAnalysisError, AudioEnergyAnalyzer


def _pcm(values):
    return struct.pack(f"<{len(values)}f", *values)


def test_analyzer_detects_energy_transient_candidates(tmp_path):
    media = tmp_path / "music.mp3"
    media.write_bytes(b"audio")
    samples = [0.1] * 100 + [0.9] * 10 + [0.1] * 100 + [0.8] * 10 + [0.1] * 100
    completed = CompletedProcess([], 0, _pcm(samples), b"")
    with patch("ai.audio_energy_analyzer.subprocess.run", return_value=completed) as run:
        markers = AudioEnergyAnalyzer().analyze(media)
    assert len(markers) >= 1
    assert all(marker.timestamp_seconds >= 0 for marker in markers)
    assert all(0 < marker.strength <= 1 for marker in markers)
    assert "-map" in run.call_args.args[0]
    assert "0:a:0" in run.call_args.args[0]
    assert run.call_args.kwargs["timeout"] == 20.0


def test_analyzer_returns_no_markers_for_near_silence(tmp_path):
    media = tmp_path / "silent.wav"
    media.write_bytes(b"audio")
    completed = CompletedProcess([], 0, _pcm([0.0] * 300), b"")
    with patch("ai.audio_energy_analyzer.subprocess.run", return_value=completed):
        assert AudioEnergyAnalyzer().analyze(media) == []


def test_analyzer_rejects_missing_and_symlink_files(tmp_path):
    analyzer = AudioEnergyAnalyzer()
    with pytest.raises(AudioAnalysisError, match="does not exist"):
        analyzer.analyze(tmp_path / "missing.mp3")
    target = tmp_path / "real.mp3"
    target.write_bytes(b"x")
    link = tmp_path / "link.mp3"
    link.symlink_to(target)
    with pytest.raises(AudioAnalysisError, match="does not exist"):
        analyzer.analyze(link)


def test_analyzer_reports_timeout(tmp_path):
    media = tmp_path / "music.mp3"
    media.write_bytes(b"x")
    with patch("ai.audio_energy_analyzer.subprocess.run", side_effect=TimeoutExpired("ffmpeg", 1)):
        with pytest.raises(AudioAnalysisError, match="time limit"):
            AudioEnergyAnalyzer().analyze(media)


def test_analyzer_reports_ffmpeg_failure(tmp_path):
    media = tmp_path / "music.mp3"
    media.write_bytes(b"x")
    completed = CompletedProcess([], 1, b"", b"invalid audio")
    with patch("ai.audio_energy_analyzer.subprocess.run", return_value=completed):
        with pytest.raises(AudioAnalysisError, match="failed"):
            AudioEnergyAnalyzer().analyze(media)


def test_analyzer_validates_configuration():
    with pytest.raises(ValueError):
        AudioEnergyAnalyzer(timeout_seconds=math.inf)
    with pytest.raises(ValueError):
        AudioEnergyAnalyzer(max_markers=121)


def test_analyzer_caps_marker_count(tmp_path):
    media = tmp_path / "music.mp3"
    media.write_bytes(b"x")
    # Alternating low/high 100 ms windows create many local energy peaks.
    levels = []
    for _ in range(180):
        levels.extend([0.1] * 10)
        levels.extend([0.9] * 10)
    completed = CompletedProcess([], 0, _pcm(levels), b"")
    with patch("ai.audio_energy_analyzer.subprocess.run", return_value=completed):
        markers = AudioEnergyAnalyzer(max_markers=12).analyze(media)
    assert len(markers) <= 12
