import asyncio
import base64
import json

import httpx
import pytest
from pydantic import BaseModel, Field

from ai.keyframe_extractor import KeyframeThumbnail
from ai.providers.base import AIProviderError
from ai.providers.openrouter_vision import OpenRouterVisionProvider


class VisionResult(BaseModel):
    caption: str = Field(min_length=1)


def test_provider_rejects_paid_models_and_invalid_configuration():
    with pytest.raises(ValueError):
        OpenRouterVisionProvider("key", model="openai/some-paid-model")
    with pytest.raises(ValueError):
        OpenRouterVisionProvider(" ")
    with pytest.raises(ValueError):
        OpenRouterVisionProvider("key", timeout_seconds=100)
    with pytest.raises(ValueError):
        OpenRouterVisionProvider("key", timeout_seconds=float("nan"))


def test_provider_accepts_free_router_and_explicit_free_models():
    assert OpenRouterVisionProvider("key").model == "openrouter/free"
    assert OpenRouterVisionProvider("key", model="google/gemma:free").model == "google/gemma:free"


def test_sends_bounded_base64_frames_and_validates_structured_response(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": json.dumps({"caption": "A person walking"})}}]}

    class FakeClient:
        def __init__(self, **kwargs):
            captured["timeout"] = kwargs["timeout"]

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, endpoint, **kwargs):
            captured["endpoint"] = endpoint
            captured["payload"] = kwargs["json"]
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    frame = KeyframeThumbnail(2.5, "image/jpeg", base64.b64encode(b"\xff\xd8jpeg\xff\xd9").decode())
    result = asyncio.run(OpenRouterVisionProvider("secret").analyze_frames(
        instruction="Make a calm travel montage",
        frames=[frame],
        response_model=VisionResult,
    ))

    assert result.caption == "A person walking"
    assert captured["payload"]["model"] == "openrouter/free"
    image_part = next(part for part in captured["payload"]["messages"][1]["content"] if part["type"] == "image_url")
    assert image_part["image_url"]["url"].endswith(base64.b64encode(b"\xff\xd8jpeg\xff\xd9").decode())


def test_rejects_too_many_frames_and_bad_image_data():
    provider = OpenRouterVisionProvider("secret")
    frames = [KeyframeThumbnail(float(i), "image/jpeg", "anBlZw==") for i in range(7)]
    with pytest.raises(AIProviderError):
        asyncio.run(provider.analyze_frames(instruction="", frames=frames, response_model=VisionResult))
    with pytest.raises(AIProviderError):
        asyncio.run(provider.analyze_frames(
            instruction="",
            frames=[KeyframeThumbnail(0, "image/jpeg", "not base64!")],
            response_model=VisionResult,
        ))


def test_provider_rejects_visual_analysis_for_unsubmitted_frame_timestamp(monkeypatch):
    from ai.visual_models import StoryboardVisualAnalysis

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": json.dumps({
                "frames": [{
                    "frame_id": "submitted-frame",
                    "timestamp_seconds": 99.0,
                    "description": "A scene",
                    "confidence": 0.8,
                }],
                "overall_summary": "A scene.",
                "editing_opportunities": [],
            })}}]}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, endpoint, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    frame = KeyframeThumbnail(2.5, "image/jpeg", base64.b64encode(b"\xff\xd8jpeg\xff\xd9").decode())
    with pytest.raises(AIProviderError, match="unrequested or duplicate frame timestamp"):
        asyncio.run(OpenRouterVisionProvider("secret").analyze_frames(
            instruction="Describe this",
            frames=[frame],
            response_model=StoryboardVisualAnalysis,
        ))


def test_provider_rejects_infinite_timestamp_from_loose_response_model(monkeypatch):
    class LooseFrame(BaseModel):
        timestamp_seconds: float

    class LooseResult(BaseModel):
        frames: list[LooseFrame]
        overall_summary: str

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": json.dumps({
                "frames": [{"timestamp_seconds": float("inf")}],
                "overall_summary": "Untrusted response",
            })}}]}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, endpoint, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    frame = KeyframeThumbnail(2.5, "image/jpeg", base64.b64encode(b"\xff\xd8jpeg\xff\xd9").decode())
    with pytest.raises(AIProviderError, match="invalid frame timestamp"):
        asyncio.run(OpenRouterVisionProvider("secret").analyze_frames(
            instruction="Describe this",
            frames=[frame],
            response_model=LooseResult,
        ))


def test_visual_analysis_model_rejects_non_finite_values_and_unbounded_text():
    from pydantic import ValidationError
    from ai.visual_models import StoryboardVisualAnalysis

    with pytest.raises(ValidationError):
        StoryboardVisualAnalysis(
            frames=[{
                "frame_id": "frame-a",
                "timestamp_seconds": float("nan"),
                "description": "A scene",
                "confidence": 0.5,
            }],
            overall_summary="A scene.",
        )
    with pytest.raises(ValidationError):
        StoryboardVisualAnalysis(
            frames=[{
                "frame_id": "frame-a",
                "timestamp_seconds": 1.0,
                "description": "A scene",
                "visible_subjects": ["x" * 121],
                "confidence": 0.5,
            }],
            overall_summary="A scene.",
        )


def test_provider_rejects_more_results_than_submitted_frames(monkeypatch):
    from ai.visual_models import StoryboardVisualAnalysis

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            frame = {
                "frame_id": "submitted-frame",
                "timestamp_seconds": 2.5,
                "description": "A scene",
                "confidence": 0.8,
            }
            return {"choices": [{"message": {"content": json.dumps({
                "frames": [frame, frame],
                "overall_summary": "A scene.",
                "editing_opportunities": [],
            })}}]}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, endpoint, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    frame = KeyframeThumbnail(2.5, "image/jpeg", base64.b64encode(b"\xff\xd8jpeg\xff\xd9").decode(), "submitted-frame")
    with pytest.raises(AIProviderError, match="duplicate storyboard frame ID"):
        asyncio.run(OpenRouterVisionProvider("secret").analyze_frames(
            instruction="Describe this",
            frames=[frame],
            response_model=StoryboardVisualAnalysis,
        ))



def test_provider_matches_frames_by_id_when_video_timestamps_collide(monkeypatch):
    from ai.visual_models import StoryboardVisualAnalysis

    submitted = [
        KeyframeThumbnail(1.5, "image/jpeg", base64.b64encode(b"\xff\xd8a\xff\xd9").decode(), "video-a:1.500"),
        KeyframeThumbnail(1.5, "image/jpeg", base64.b64encode(b"\xff\xd8b\xff\xd9").decode(), "video-b:1.500"),
    ]

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": json.dumps({
                "frames": [
                    {"frame_id": "video-b:1.500", "timestamp_seconds": 1.5, "description": "Second video", "confidence": 0.8},
                    {"frame_id": "video-a:1.500", "timestamp_seconds": 1.5, "description": "First video", "confidence": 0.9},
                ],
                "overall_summary": "Two distinct source videos.",
            })}}]}

    class FakeClient:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def post(self, endpoint, **kwargs): return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    result = asyncio.run(OpenRouterVisionProvider("secret").analyze_frames(
        instruction="Compare these clips",
        frames=submitted,
        response_model=StoryboardVisualAnalysis,
    ))
    assert [item.frame_id for item in result.frames] == ["video-b:1.500", "video-a:1.500"]


def test_provider_rejects_mixed_frame_id_mode_before_transmitting_images(monkeypatch):
    provider = OpenRouterVisionProvider("secret")
    frames = [
        KeyframeThumbnail(1.0, "image/jpeg", base64.b64encode(b"\xff\xd8a\xff\xd9").decode(), "video-a:1.000"),
        KeyframeThumbnail(2.0, "image/jpeg", base64.b64encode(b"\xff\xd8b\xff\xd9").decode(), ""),
    ]

    class NoNetworkClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            pytest.fail("Mixed frame-ID input must be rejected before network transmission.")

    monkeypatch.setattr(httpx, "AsyncClient", NoNetworkClient)
    with pytest.raises(AIProviderError, match="every frame or none"):
        asyncio.run(provider.analyze_frames(
            instruction="Describe these frames",
            frames=frames,
            response_model=VisionResult,
        ))


def test_provider_rejects_duplicate_submitted_frame_ids_before_transmitting_images(monkeypatch):
    provider = OpenRouterVisionProvider("secret")
    image_data = base64.b64encode(b"\xff\xd8jpeg\xff\xd9").decode()
    frames = [
        KeyframeThumbnail(1.0, "image/jpeg", image_data, "duplicate-id"),
        KeyframeThumbnail(2.0, "image/jpeg", image_data, "duplicate-id"),
    ]

    class NoNetworkClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            pytest.fail("Duplicate submitted IDs must be rejected before network transmission.")

    monkeypatch.setattr(httpx, "AsyncClient", NoNetworkClient)
    with pytest.raises(AIProviderError, match="must be unique"):
        asyncio.run(provider.analyze_frames(
            instruction="Describe these frames",
            frames=frames,
            response_model=VisionResult,
        ))



@pytest.mark.parametrize("timestamps", [[1.0, 1.0], [1.0, 1.1], [1.0, 1.099]])
def test_provider_rejects_ambiguous_timestamp_only_frames_before_upload(monkeypatch, timestamps):
    provider = OpenRouterVisionProvider("secret")
    image_data = base64.b64encode(b"\xff\xd8jpeg\xff\xd9").decode()
    frames = [
        KeyframeThumbnail(timestamp, "image/jpeg", image_data)
        for timestamp in timestamps
    ]

    class NoNetworkClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            pytest.fail("Ambiguous timestamp-only frames must be rejected before upload.")

    monkeypatch.setattr(httpx, "AsyncClient", NoNetworkClient)
    with pytest.raises(AIProviderError, match="non-overlapping timestamps"):
        asyncio.run(provider.analyze_frames(
            instruction="Describe these frames",
            frames=frames,
            response_model=VisionResult,
        ))


def test_provider_rejects_blank_frame_ids_before_upload(monkeypatch):
    provider = OpenRouterVisionProvider("secret")
    image_data = base64.b64encode(b"\xff\xd8jpeg\xff\xd9").decode()
    frames = [
        KeyframeThumbnail(1.0, "image/jpeg", image_data, "   "),
        KeyframeThumbnail(2.0, "image/jpeg", image_data, "video-b:2.000"),
    ]

    class NoNetworkClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            pytest.fail("Blank frame IDs must be rejected before upload.")

    monkeypatch.setattr(httpx, "AsyncClient", NoNetworkClient)
    with pytest.raises(AIProviderError, match="every frame or none"):
        asyncio.run(provider.analyze_frames(
            instruction="Describe these frames",
            frames=frames,
            response_model=VisionResult,
        ))


def test_provider_accepts_unique_timestamp_only_frames(monkeypatch):
    from ai.visual_models import StoryboardVisualAnalysis

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": json.dumps({
                "frames": [
                    {"frame_id": "UNASSIGNED", "timestamp_seconds": 1.0, "description": "First scene", "confidence": 0.8},
                    {"frame_id": "UNASSIGNED", "timestamp_seconds": 2.0, "description": "Second scene", "confidence": 0.9},
                ],
                "overall_summary": "Two scenes.",
            })}}]}

    class FakeClient:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def post(self, endpoint, **kwargs): return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    frames = [
        KeyframeThumbnail(1.0, "image/jpeg", base64.b64encode(b"\xff\xd8a\xff\xd9").decode()),
        KeyframeThumbnail(2.0, "image/jpeg", base64.b64encode(b"\xff\xd8b\xff\xd9").decode()),
    ]
    result = asyncio.run(OpenRouterVisionProvider("secret").analyze_frames(
        instruction="Describe these frames",
        frames=frames,
        response_model=StoryboardVisualAnalysis,
    ))
    assert [item.timestamp_seconds for item in result.frames] == [1.0, 2.0]
