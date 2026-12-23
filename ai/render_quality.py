"""Technical inspection of the actual rendered video output.

This is a media-integrity and timeline-conformance check, not semantic or
creative evaluation. It never changes or rerenders the output.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path


@dataclass(frozen=True, slots=True)
class RenderQualityReport:
    duration_seconds: float
    width: int
    height: int
    frame_rate: float
    video_codec: str
    has_audio: bool
    warnings: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not self.warnings

    @property
    def summary(self) -> str:
        state = "PASS" if self.passed else "REVIEW"
        audio = "audio present" if self.has_audio else "no audio stream"
        return (
            f"{state} — {self.width}×{self.height}, "
            f"{self.frame_rate:.2f} FPS, {self.duration_seconds:.2f}s, "
            f"{self.video_codec}, {audio}"
        )


class RenderQualityInspector:
    """Check output readability and compare key output facts with the edit plan."""

    def __init__(self, ffmpeg) -> None:
        self.ffmpeg = ffmpeg

    def inspect(
        self,
        output_path: str | Path,
        *,
        expected_duration_seconds: float,
        expected_audio: bool = False,
    ) -> RenderQualityReport:
        path = Path(output_path)
        if not path.is_file() or path.stat().st_size <= 0:
            raise ValueError("Rendered output is missing or empty.")
        if (
            isinstance(expected_duration_seconds, bool)
            or not isinstance(expected_duration_seconds, (int, float))
            or not math.isfinite(expected_duration_seconds)
            or expected_duration_seconds <= 0
        ):
            raise ValueError("Expected timeline duration must be finite and positive.")

        # FFprobe parses the actual encoded file, not the source assets or plan.
        info = self.ffmpeg.probe(path)
        warnings: list[str] = []
        tolerance = max(1.0, 2.0 / max(info.frame_rate, 1.0))
        drift = abs(info.duration_seconds - float(expected_duration_seconds))
        if drift > tolerance:
            warnings.append(
                f"Rendered duration differs from the timeline by {drift:.2f}s "
                f"(allowed tolerance {tolerance:.2f}s)."
            )
        if expected_audio and not info.has_audio:
            warnings.append(
                "The timeline contains an audio track, but the rendered file has no audio stream."
            )
        if info.width % 2 or info.height % 2:
            warnings.append(
                "The rendered dimensions are odd; check compatibility with the intended playback target."
            )

        return RenderQualityReport(
            duration_seconds=info.duration_seconds,
            width=info.width,
            height=info.height,
            frame_rate=info.frame_rate,
            video_codec=info.video_codec,
            has_audio=info.has_audio,
            warnings=tuple(warnings),
        )
