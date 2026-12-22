"""Bounded local extraction of small storyboard keyframe thumbnails."""
from __future__ import annotations

import math
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path


class KeyframeExtractionError(RuntimeError):
    """Raised when a thumbnail cannot be extracted safely."""


@dataclass(frozen=True)
class KeyframeThumbnail:
    timestamp_seconds: float
    mime_type: str
    data_base64: str
    # Stable per-storyboard identifier; assigned by the project preview layer.
    frame_id: str = ""


class KeyframeExtractor:
    """Extract a small number of low-resolution JPEGs without retaining video frames in RAM."""

    def __init__(
        self,
        ffmpeg_path: str = "ffmpeg",
        *,
        timeout_seconds: int = 4,
        max_thumbnails: int = 6,
        max_bytes_per_thumbnail: int = 120_000,
        max_width: int = 320,
    ) -> None:
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        if max_thumbnails <= 0 or max_bytes_per_thumbnail <= 0:
            raise ValueError("extraction limits must be positive")
        if max_width < 64 or max_width > 640:
            raise ValueError("max_width must be between 64 and 640")
        self.ffmpeg_path = ffmpeg_path
        self.timeout_seconds = timeout_seconds
        self.max_thumbnails = max_thumbnails
        self.max_bytes_per_thumbnail = max_bytes_per_thumbnail
        self.max_width = max_width

    def extract(
        self, media_path: str | Path, timestamps: list[float]
    ) -> list[KeyframeThumbnail]:
        source = Path(media_path)
        if not source.is_file() or source.is_symlink():
            raise KeyframeExtractionError("Media file is missing or not a regular file")

        results: list[KeyframeThumbnail] = []
        candidates = sorted({value for value in timestamps if math.isfinite(value) and value >= 0})
        if len(candidates) > self.max_thumbnails:
            last = len(candidates) - 1
            indexes = [
                round(index * last / (self.max_thumbnails - 1))
                for index in range(self.max_thumbnails)
            ] if self.max_thumbnails > 1 else [0]
            candidates = [candidates[index] for index in indexes]
        # A private temporary directory is automatically removed, including on errors.
        with tempfile.TemporaryDirectory(prefix="just-an-edit-frames-") as temp_dir:
            root = Path(temp_dir)
            for timestamp in candidates:
                output = root / f"frame-{len(results):02d}.jpg"
                command = [
                    self.ffmpeg_path, "-hide_banner", "-loglevel", "error",
                    "-nostdin", "-y", "-ss", f"{timestamp:.3f}", "-i", str(source),
                    "-frames:v", "1", "-an",
                    "-vf", f"scale='min({self.max_width},iw)':-2",
                    "-q:v", "8", "-f", "image2", str(output),
                ]
                try:
                    completed = subprocess.run(
                        command, capture_output=True, text=True,
                        timeout=self.timeout_seconds, check=False,
                    )
                except subprocess.TimeoutExpired as exc:
                    continue
                except OSError as exc:
                    raise KeyframeExtractionError("FFmpeg could not be started") from exc
                if completed.returncode != 0 or not output.is_file():
                    continue
                try:
                    size = output.stat().st_size
                    if size <= 0 or size > self.max_bytes_per_thumbnail:
                        continue
                    import base64
                    encoded = base64.b64encode(output.read_bytes()).decode("ascii")
                except OSError:
                    continue
                results.append(KeyframeThumbnail(
                    timestamp_seconds=timestamp,
                    mime_type="image/jpeg",
                    data_base64=encoded,
                ))
        return results
