"""Local, bounded audio-energy analysis for review-only editing suggestions.

Energy peaks are transient candidates, not verified musical beats or BPM.
"""
from __future__ import annotations

import math
import os
import statistics
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path


class AudioAnalysisError(RuntimeError):
    """Raised when local audio analysis cannot safely complete."""


@dataclass(frozen=True)
class AudioEnergyMarker:
    timestamp_seconds: float
    strength: float


class AudioEnergyAnalyzer:
    """Extract a small mono energy envelope with FFmpeg; never uploads media."""

    SAMPLE_RATE = 100
    WINDOW_SECONDS = 0.1
    MAX_ANALYSIS_SECONDS = 600.0
    MAX_MARKERS = 120

    def __init__(self, *, timeout_seconds: float = 20.0, max_markers: int = 120):
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        if not 1 <= max_markers <= self.MAX_MARKERS:
            raise ValueError("max_markers must be between 1 and 120")
        self.timeout_seconds = timeout_seconds
        self.max_markers = max_markers

    def analyze(self, media_path: str | Path) -> list[AudioEnergyMarker]:
        path = Path(media_path)
        if path.is_symlink() or not path.is_file():
            raise AudioAnalysisError("Audio file does not exist or is not a regular file")
        command = [
            "ffmpeg", "-nostdin", "-hide_banner", "-v", "error",
            "-i", str(path), "-map", "0:a:0", "-vn",
            "-t", str(self.MAX_ANALYSIS_SECONDS),
            "-ac", "1", "-ar", str(self.SAMPLE_RATE),
            "-f", "f32le", "pipe:1",
        ]
        try:
            completed = subprocess.run(
                command, capture_output=True, check=False,
                timeout=self.timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            raise AudioAnalysisError("Audio analysis exceeded its time limit") from exc
        except OSError as exc:
            raise AudioAnalysisError("FFmpeg could not be started") from exc
        if completed.returncode != 0:
            detail = completed.stderr.decode("utf-8", errors="replace")[-300:]
            raise AudioAnalysisError(f"FFmpeg audio analysis failed: {detail}")
        raw = completed.stdout
        usable_bytes = len(raw) - (len(raw) % 4)
        if usable_bytes < 4:
            raise AudioAnalysisError("No decodable audio samples were found")

        sample_count = usable_bytes // 4
        samples = struct.unpack(f"<{sample_count}f", raw[:usable_bytes])
        window_samples = max(1, round(self.SAMPLE_RATE * self.WINDOW_SECONDS))
        envelope = []
        for start in range(0, len(samples), window_samples):
            chunk = samples[start:start + window_samples]
            finite = [value for value in chunk if math.isfinite(value)]
            if not finite:
                envelope.append(0.0)
                continue
            envelope.append(math.sqrt(sum(value * value for value in finite) / len(finite)))

        positive = [value for value in envelope if value > 1e-8]
        if len(positive) < 3:
            return []
        baseline = statistics.median(positive)
        peak_floor = max(baseline * 1.8, max(positive) * 0.12, 1e-5)
        candidates = []
        for index in range(1, len(envelope) - 1):
            value = envelope[index]
            if value < peak_floor or value < envelope[index - 1] or value <= envelope[index + 1]:
                continue
            timestamp = index * self.WINDOW_SECONDS
            if candidates and timestamp - candidates[-1].timestamp_seconds < 0.25:
                if value > candidates[-1].strength:
                    candidates[-1] = AudioEnergyMarker(timestamp, round(value, 6))
                continue
            candidates.append(AudioEnergyMarker(timestamp, round(value, 6)))

        if len(candidates) <= self.max_markers:
            return candidates
        stride = (len(candidates) - 1) / (self.max_markers - 1)
        indexes = [round(index * stride) for index in range(self.max_markers)]
        return [candidates[index] for index in indexes]
