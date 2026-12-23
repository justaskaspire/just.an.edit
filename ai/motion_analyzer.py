"""Bounded local pixel-change sampling for weak shot-pacing evidence.

This measures frame-to-frame pixel change at low resolution. It cannot identify
actions, people, objects, camera motion, or story meaning.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import subprocess


@dataclass(frozen=True, slots=True)
class MotionActivity:
    level: str
    sample_count: int
    mean_difference: float


class MotionAnalysisError(RuntimeError):
    """Raised when bounded local motion sampling cannot run."""


class LocalMotionAnalyzer:
    """Estimate coarse visual activity using one 64×36 grayscale sample per second."""

    WIDTH = 64
    HEIGHT = 36
    FRAME_BYTES = WIDTH * HEIGHT

    def __init__(
        self,
        ffmpeg_path: str = "ffmpeg",
        *,
        timeout_seconds: int = 8,
        max_samples: int = 300,
    ) -> None:
        if timeout_seconds <= 0 or max_samples < 4:
            raise ValueError("Motion-analysis limits must be positive and allow at least four frames.")
        self.ffmpeg_path = ffmpeg_path
        self.timeout_seconds = timeout_seconds
        self.max_samples = min(max_samples, 1200)

    def analyze(self, media_path: str | Path, scenes) -> dict[int, MotionActivity]:
        source = Path(media_path)
        if not source.is_file() or source.is_symlink():
            raise MotionAnalysisError("Motion-analysis source is missing or unsafe.")

        command = [
            self.ffmpeg_path, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-i", str(source),
            "-vf", f"fps=1,scale={self.WIDTH}:{self.HEIGHT}:flags=area,format=gray",
            "-an", "-frames:v", str(self.max_samples + 1),
            "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
        ]
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                timeout=self.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise MotionAnalysisError("Local motion sampling exceeded its time limit.") from exc
        except OSError as exc:
            raise MotionAnalysisError("FFmpeg could not start local motion sampling.") from exc
        if result.returncode != 0:
            raise MotionAnalysisError("FFmpeg local motion sampling failed.")

        raw = result.stdout or b""
        frame_count = min(len(raw) // self.FRAME_BYTES, self.max_samples + 1)
        if frame_count < 4:
            return {}

        values: dict[int, list[float]] = {scene.index: [] for scene in scenes}
        for frame_index in range(1, frame_count):
            timestamp = float(frame_index)
            scene = next(
                (
                    candidate for candidate in scenes
                    if candidate.start_seconds <= timestamp < candidate.end_seconds
                ),
                None,
            )
            if scene is None:
                continue
            offset = frame_index * self.FRAME_BYTES
            previous_offset = (frame_index - 1) * self.FRAME_BYTES
            current = raw[offset:offset + self.FRAME_BYTES]
            previous = raw[previous_offset:previous_offset + self.FRAME_BYTES]
            difference = sum(
                abs(left - right) for left, right in zip(current, previous)
            ) / self.FRAME_BYTES
            values[scene.index].append(difference)

        results: dict[int, MotionActivity] = {}
        for scene_index, differences in values.items():
            if len(differences) < 3:
                continue
            mean_difference = sum(differences) / len(differences)
            # Deliberately coarse, uncalibrated thresholds. This is only a
            # weak pacing hint and is never described as action recognition.
            level = (
                "low" if mean_difference <= 2.0
                else "moderate" if mean_difference <= 8.0
                else "high"
            )
            results[scene_index] = MotionActivity(
                level=level,
                sample_count=len(differences),
                mean_difference=round(mean_difference, 3),
            )
        return results
