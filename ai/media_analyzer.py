"""Lightweight media analysis using metadata already stored by media intake."""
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
            if asset.duration_seconds is None:
                observations.append("Duration is not available in stored metadata.")
            if asset.kind in {"video", "image"} and (asset.width is None or asset.height is None):
                observations.append("Frame dimensions are not available in stored metadata.")
            results.append(MediaAnalysis(
                asset_id=asset.id,
                filename=asset.original_filename,
                kind=str(getattr(asset.kind, "value", asset.kind)),
                duration_seconds=asset.duration_seconds,
                width=asset.width,
                height=asset.height,
                frame_rate=asset.frame_rate,
                has_audio=asset.has_audio,
                observations=observations,
            ))
        return results
