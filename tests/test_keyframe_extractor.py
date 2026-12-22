from pathlib import Path
import subprocess

import pytest

from ai.keyframe_extractor import KeyframeExtractor, KeyframeExtractionError


def test_extracts_bounded_small_jpegs_and_cleans_temporary_files(tmp_path, monkeypatch):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    output_paths = []

    def fake_run(command, **kwargs):
        output = Path(command[-1])
        output.write_bytes(b"jpeg-data")
        output_paths.append(output)
        assert "-frames:v" in command
        assert "320" in " ".join(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("ai.keyframe_extractor.subprocess.run", fake_run)
    result = KeyframeExtractor(max_thumbnails=2).extract(source, [1.0, 2.0, 3.0])

    assert len(result) == 2
    assert [item.timestamp_seconds for item in result] == [1.0, 3.0]
    assert all(item.mime_type == "image/jpeg" for item in result)
    assert all(item.data_base64 == "anBlZy1kYXRh" for item in result)
    assert all(not path.exists() for path in output_paths)


def test_skips_oversized_and_failed_frames(tmp_path, monkeypatch):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    calls = 0

    def fake_run(command, **kwargs):
        nonlocal calls
        calls += 1
        output = Path(command[-1])
        if calls == 1:
            output.write_bytes(b"x" * 20)
            return subprocess.CompletedProcess(command, 0, "", "")
        return subprocess.CompletedProcess(command, 1, "", "decode error")

    monkeypatch.setattr("ai.keyframe_extractor.subprocess.run", fake_run)
    result = KeyframeExtractor(max_bytes_per_thumbnail=10).extract(source, [1.0, 2.0])
    assert result == []


def test_rejects_missing_or_symlink_source(tmp_path):
    extractor = KeyframeExtractor()
    with pytest.raises(KeyframeExtractionError):
        extractor.extract(tmp_path / "missing.mp4", [1.0])


def test_validates_resource_limits():
    with pytest.raises(ValueError):
        KeyframeExtractor(max_width=1000)
    with pytest.raises(ValueError):
        KeyframeExtractor(timeout_seconds=0)
    with pytest.raises(ValueError):
        KeyframeExtractor(timeout_seconds=float("nan"))


def test_filters_non_finite_negative_and_duplicate_timestamps(tmp_path, monkeypatch):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    seen = []

    def fake_run(command, **kwargs):
        seen.append(command[command.index("-ss") + 1])
        Path(command[-1]).write_bytes(b"jpeg")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("ai.keyframe_extractor.subprocess.run", fake_run)
    result = KeyframeExtractor().extract(
        source, [2.0, float("nan"), 1.0, 2.0, float("inf"), -1.0]
    )
    assert seen == ["1.000", "2.000"]
    assert [item.timestamp_seconds for item in result] == [1.0, 2.0]
