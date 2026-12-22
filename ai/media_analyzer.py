"""Lightweight media analysis using metadata already stored by media intake."""
import math

from core.models import MediaAsset
from ai.models import MediaAnalysis


class MediaAnalyzer:
    """Report verified technical metadata without inventing scene descriptions."""

    def analyze(self, assets: list[MediaAsset]) -> list[MediaAnalysis]:
        results = []
        for asset in assets:
            observations = []
            if asset.kind == "video" and asset.has_audio is False:
                observations.append("Video asset has no audio stream according to stored metadata.")
            duration = asset.duration_seconds
            if duration is not None and (not math.isfinite(duration) or duration <= 0):
                observations.append("Duration metadata is invalid and was excluded from analysis.")
                duration = None
            elif duration is None:
                observations.append("Duration is not available in stored metadata.")

            frame_rate = asset.frame_rate
            if frame_rate is not None and (not math.isfinite(frame_rate) or frame_rate <= 0 or frame_rate > 240):
                observations.append("Frame-rate metadata is invalid and was excluded from analysis.")
                frame_rate = None
            if asset.kind in {"video", "image"} and (asset.width is None or asset.height is None):
                observations.append("Frame dimensions are not available in stored metadata.")
            results.append(MediaAnalysis(
                asset_id=asset.id,
                filename=asset.original_filename,
                kind=str(getattr(asset.kind, "value", asset.kind)),
                duration_seconds=duration,
                width=asset.width,
                height=asset.height,
                frame_rate=frame_rate,
                has_audio=asset.has_audio,
                observations=observations,
            ))
        return results
