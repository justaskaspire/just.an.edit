"""Bounded local frame-difference activity measurements using FFmpeg.

The score is a coarse image-change signal, not semantic motion understanding.
Camera movement, flicker, compression noise, and cuts can all affect it.
"""
from __future__ import annotations

import math
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


_FRAME_BLOCK = re.compile(r"frame:\s*\d+\s+pts:\s*-?\d+\s+pts_time:([0-9.eE+-]+)([\s\S]*?)(?=\nframe:|\Z)")
_YAVG = re.compile(r"lavfi\.signalstats\.YAVG=([0-9.eE+-]+)")


class MotionAnalysisError(RuntimeError):
    """Raised when local frame-difference analysis cannot be completed."""


@dataclass(frozen=True)
class SceneMotionActivity:
    start_seconds: float
    end_seconds: float
    sample_count: int
    mean_activity: float
    peak_activity: float
    level: str


class MotionActivityAnalyzer:
    """Measure sampled adjacent-frame luminance differences without storing frames."""

    def __init__(
        self,
        ffmpeg_path: str = "ffmpeg",
        *,
        sample_rate: float = 2.0,
        timeout_seconds: int = 20,
        max_duration_seconds: int = 600,
        max_samples: int = 1200,
    ) -> None:
        if not math.isfinite(sample_rate) or not 0.5 <= sample_rate <= 5:
            raise ValueError("sample_rate must be between 0.5 and 5")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        if max_duration_seconds <= 0 or max_samples <= 0:
            raise ValueError("analysis limits must be positive")
        if max_samples < sample_rate * max_duration_seconds:
            raise ValueError("max_samples must cover the configured duration and sample rate")
        self.ffmpeg_path = ffmpeg_path
        self.sample_rate = sample_rate
        self.timeout_seconds = timeout_seconds
        self.max_duration_seconds = max_duration_seconds
        self.max_samples = max_samples

    def analyze_scenes(self, media_path: str | Path, scenes) -> list[SceneMotionActivity]:
        path = Path(media_path)
        if not path.is_file() or path.is_symlink():
            raise MotionAnalysisError("Media file is missing or is not a regular file")
        if not scenes:
            return []

        filter_graph = (
            f"fps={self.sample_rate:g},"
            "tblend=all_mode=difference,"
            "signalstats,metadata=print"
        )
        command = [
            self.ffmpeg_path, "-hide_banner", "-nostats",
            "-t", str(self.max_duration_seconds),
            "-i", str(path), "-vf", filter_graph,
            "-an", "-frames:v", str(self.max_samples),
            "-f", "null", "-",
        ]
        try:
            result = subprocess.run(
                command, capture_output=True, text=True,
                timeout=self.timeout_seconds, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise MotionAnalysisError("Motion analysis exceeded its time limit") from exc
        except OSError as exc:
            raise MotionAnalysisError("FFmpeg could not be started") from exc
        if result.returncode != 0:
            detail = (result.stderr or "unknown FFmpeg error").strip().splitlines()
            message = detail[-1][:240] if detail else "unknown FFmpeg error"
            raise MotionAnalysisError(f"Motion analysis failed: {message}")

        samples: list[tuple[float, float]] = []
        for block in _FRAME_BLOCK.finditer(result.stderr or ""):
            try:
                timestamp = float(block.group(1))
                yavg_match = _YAVG.search(block.group(2))
                if yavg_match is None:
                    continue
                difference = float(yavg_match.group(1))
            except (TypeError, ValueError, OverflowError):
                continue
            if not math.isfinite(timestamp) or timestamp < 0:
                continue
            if not math.isfinite(difference) or not 0 <= difference <= 255:
                continue
            samples.append((timestamp, difference / 255.0))

        samples.sort(key=lambda item: item[0])
        output = []
        for scene in scenes:
            start = float(scene.start_seconds)
            end = float(scene.end_seconds)
            if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
                continue
            values = [
                score for timestamp, score in samples
                if start <= timestamp < end
            ]
            if not values:
                continue
            mean_activity = sum(values) / len(values)
            peak_activity = max(values)
            # These are rough display bands, not calibrated motion classes.
            if mean_activity < 0.01:
                level = "low"
            elif mean_activity < 0.04:
                level = "moderate"
            else:
                level = "high"
            output.append(SceneMotionActivity(
                start_seconds=start,
                end_seconds=end,
                sample_count=len(values),
                mean_activity=round(mean_activity, 4),
                peak_activity=round(peak_activity, 4),
                level=level,
            ))
        return output
