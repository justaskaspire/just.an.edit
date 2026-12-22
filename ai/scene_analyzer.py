"""Low-memory scene-boundary detection using FFmpeg's scene-change filter.

This detects visual transitions only. It does not identify people, objects,
activities, story meaning, or other semantic content.
"""
from __future__ import annotations

import math
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


_PTS_TIME = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")


class SceneAnalysisError(RuntimeError):
    """Raised when FFmpeg cannot analyze the supplied media."""


@dataclass(frozen=True)
class SceneBoundary:
    timestamp_seconds: float


class SceneAnalyzer:
    """Detect candidate scene changes without decoding frames into Python RAM."""

    def __init__(
        self,
        ffmpeg_path: str = "ffmpeg",
        *,
        threshold: float = 0.35,
        timeout_seconds: int = 90,
        max_boundaries: int = 100,
    ) -> None:
        if not math.isfinite(threshold) or not 0.05 <= threshold <= 0.95:
            raise ValueError("threshold must be finite and between 0.05 and 0.95")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0 or max_boundaries <= 0:
            raise ValueError("timeout must be finite and max_boundaries must be positive")
        self.ffmpeg_path = ffmpeg_path
        self.threshold = threshold
        self.timeout_seconds = timeout_seconds
        self.max_boundaries = max_boundaries

    def analyze(self, media_path: str | Path) -> list[SceneBoundary]:
        path = Path(media_path)
        if not path.is_file():
            raise SceneAnalysisError("Media file does not exist")

        # FFmpeg decodes and evaluates frames in its own process. No frame
        # images are retained or loaded into Python memory.
        filter_graph = f"select='gt(scene,{self.threshold})',showinfo"
        command = [
            self.ffmpeg_path,
            "-hide_banner",
            "-nostats",
            "-i", str(path),
            "-vf", filter_graph,
            "-an",
            "-frames:v", str(self.max_boundaries),
            "-f", "null",
            "-",
        ]
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise SceneAnalysisError("Scene analysis exceeded its time limit") from exc
        except OSError as exc:
            raise SceneAnalysisError("FFmpeg could not be started") from exc

        if result.returncode != 0:
            detail = (result.stderr or "unknown FFmpeg error").strip().splitlines()
            message = detail[-1][:300] if detail else "unknown FFmpeg error"
            raise SceneAnalysisError(f"FFmpeg scene analysis failed: {message}")

        boundaries: list[SceneBoundary] = []
        for match in _PTS_TIME.finditer(result.stderr or ""):
            timestamp = float(match.group(1))
            if not math.isfinite(timestamp) or timestamp <= 0:
                continue
            if boundaries and timestamp <= boundaries[-1].timestamp_seconds:
                continue
            boundaries.append(SceneBoundary(timestamp_seconds=timestamp))
            if len(boundaries) >= self.max_boundaries:
                break
        return boundaries
