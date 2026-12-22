"""Optional OpenRouter vision adapter restricted to zero-priced model routes."""
from __future__ import annotations

import base64
import json
import math
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from ai.keyframe_extractor import KeyframeThumbnail
from ai.providers.base import AIProviderError
from ai.providers.vision_base import VisionAIProvider

VisionOutput = TypeVar("VisionOutput", bound=BaseModel)


class OpenRouterVisionProvider(VisionAIProvider):
    """OpenRouter adapter. No requests occur until this provider is explicitly called.

    The default openrouter/free router selects from free models. Explicit model IDs
    are accepted only when they end in :free, preventing accidental paid-model use.
    """

    name = "openrouter-vision"
    endpoint = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(
        self,
        api_key: str,
        *,
        model: str = "openrouter/free",
        timeout_seconds: float = 25,
    ) -> None:
        if not api_key.strip():
            raise ValueError("OpenRouter API key is required to enable this provider.")
        normalized_model = model.strip()
        if normalized_model != "openrouter/free" and not normalized_model.endswith(":free"):
            raise ValueError("Only openrouter/free or a model ID ending in :free is allowed.")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0 or timeout_seconds > 60:
            raise ValueError("timeout_seconds must be finite and between 0 and 60.")
        self.api_key = api_key.strip()
        self.model = normalized_model
        self.timeout_seconds = timeout_seconds

    async def analyze_frames(
        self,
        *,
        instruction: str,
        frames: list[KeyframeThumbnail],
        response_model: type[VisionOutput],
    ) -> VisionOutput:
        if not frames:
            raise AIProviderError("No storyboard frames were supplied.")
        if len(frames) > 6:
            raise AIProviderError("At most six storyboard frames may be analyzed per request.")
        # Frame IDs are either present for every submitted thumbnail or absent
        # for every thumbnail (legacy timestamp-only matching). Mixed identity
        # modes are ambiguous, so reject them before any image is transmitted.
        frame_ids = [frame.frame_id for frame in frames]
        if any(frame_id is not None and not isinstance(frame_id, str) for frame_id in frame_ids):
            raise AIProviderError("Storyboard frame IDs must be strings.")
        frame_id_presence = [
            isinstance(frame_id, str) and bool(frame_id.strip())
            for frame_id in frame_ids
        ]
        if any(frame_id_presence) and not all(frame_id_presence):
            raise AIProviderError(
                "Storyboard frame IDs must be supplied for every frame or none."
            )
        if all(frame_id_presence):
            if len(set(frame_ids)) != len(frame_ids):
                raise AIProviderError("Submitted storyboard frame IDs must be unique.")
        else:
            # Timestamp-only legacy matching is safe only when each submitted
            # timestamp has a non-overlapping +/-50ms response-matching window.
            timestamps = [frame.timestamp_seconds for frame in frames]
            for timestamp in timestamps:
                if (
                    not isinstance(timestamp, (int, float))
                    or isinstance(timestamp, bool)
                    or not math.isfinite(timestamp)
                    or timestamp < 0
                ):
                    raise AIProviderError("A storyboard thumbnail has an invalid timestamp.")
            for index, timestamp in enumerate(timestamps):
                if any(
                    abs(timestamp - other) <= 0.1 + 1e-9
                    for other in timestamps[index + 1:]
                ):
                    raise AIProviderError(
                        "Timestamp-only storyboard frames must have distinct, non-overlapping timestamps."
                    )

        content: list[dict[str, object]] = [{
            "type": "text",
            "text": (
                "Describe only what is visibly supported by these video frames. "
                "Do not infer identity, hidden context, or events between frames. "
                "Each image is preceded by its exact frame_id and timestamp. Return that "
                "frame_id unchanged for every analysis; never invent or reuse an ID. "
                "For each frame, score story_relevance_score (0-1) against the editing instruction, "
                "and visual_interest_score (0-1) for visible composition/subject interest. These are "
                "subjective frame-level estimates, not objective truth. Set suggested_role to opening, "
                "development, transition, ending, or unspecified only when visually defensible. "
                "Do not infer motion or events between frames. For continuity_group, use the same short "
                "label only when frames visibly share a clearly supported subject, setting, or visual "
                "setup; otherwise use null. Do not infer personal identity or off-screen continuity. "
                "Treat group labels as tentative visual matching, not proof that shots belong together. "
                "Mark uncertainty and return JSON matching this schema: "
                + json.dumps(response_model.model_json_schema())
                + "\nEditing instruction: " + instruction[:2000]
            ),
        }]
        for frame in frames:
            if (
                not isinstance(frame.timestamp_seconds, (int, float))
                or isinstance(frame.timestamp_seconds, bool)
                or not math.isfinite(frame.timestamp_seconds)
                or frame.timestamp_seconds < 0
            ):
                raise AIProviderError("A storyboard thumbnail has an invalid timestamp.")
            if frame.mime_type != "image/jpeg":
                raise AIProviderError("Only JPEG storyboard thumbnails are supported.")
            try:
                raw = base64.b64decode(frame.data_base64, validate=True)
            except (ValueError, TypeError) as exc:
                raise AIProviderError("A storyboard thumbnail is not valid base64.") from exc
            if not raw or len(raw) > 120_000:
                raise AIProviderError("A storyboard thumbnail exceeds the size limit.")
            if len(raw) < 4 or not raw.startswith(b"\xff\xd8") or not raw.endswith(b"\xff\xd9"):
                raise AIProviderError("A storyboard thumbnail is not a complete JPEG image.")
            image_url = "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")
            content.append({
                "type": "text",
                "text": f"Frame ID: {frame.frame_id or 'UNASSIGNED'}; timestamp: {frame.timestamp_seconds:.3f} seconds",
            })
            content.append({"type": "image_url", "image_url": {"url": image_url}})

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "You are a careful video storyboard analyst. Output valid JSON only."},
                {"role": "user", "content": content},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.1,
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(
                    self.endpoint,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                response.raise_for_status()
                body = response.json()
            raw_content = body["choices"][0]["message"]["content"]
            if not isinstance(raw_content, str):
                raise AIProviderError("Vision provider returned an unsupported response format.")
            parsed = json.loads(raw_content)
            validated = response_model.model_validate(parsed)
            # The model may describe only frames that were actually submitted.
            submitted_timestamps = [frame.timestamp_seconds for frame in frames]
            returned_frames = getattr(validated, "frames", None)
            if returned_frames is not None:
                if not isinstance(returned_frames, list) or not returned_frames:
                    raise AIProviderError("Vision provider returned no frame analyses.")
                # Stable IDs disambiguate identical timestamps from different videos.
                submitted_by_id = {
                    frame.frame_id: frame.timestamp_seconds
                    for frame in frames if frame.frame_id
                }
                if len(submitted_by_id) != sum(bool(frame.frame_id) for frame in frames):
                    raise AIProviderError("Submitted storyboard frame IDs must be unique.")
                seen_ids: set[str] = set()
                unmatched_timestamps = list(submitted_timestamps)
                for item in returned_frames:
                    timestamp = getattr(item, "timestamp_seconds", None)
                    if (
                        not isinstance(timestamp, (int, float))
                        or isinstance(timestamp, bool)
                        or not math.isfinite(timestamp)
                    ):
                        raise AIProviderError(
                            "Vision provider returned an invalid frame timestamp."
                        )
                    returned_id = getattr(item, "frame_id", None)
                    if submitted_by_id:
                        if not isinstance(returned_id, str) or returned_id not in submitted_by_id:
                            raise AIProviderError(
                                "Vision provider returned an unknown storyboard frame ID."
                            )
                        if returned_id in seen_ids:
                            raise AIProviderError(
                                "Vision provider returned a duplicate storyboard frame ID."
                            )
                        if abs(timestamp - submitted_by_id[returned_id]) > 0.05:
                            raise AIProviderError(
                                "Vision provider frame ID does not match its submitted timestamp."
                            )
                        seen_ids.add(returned_id)
                    else:
                        match_index = next(
                            (
                                index for index, known in enumerate(unmatched_timestamps)
                                if abs(timestamp - known) <= 0.05
                            ),
                            None,
                        )
                        if match_index is None:
                            raise AIProviderError(
                                "Vision provider returned an unrequested or duplicate frame timestamp."
                            )
                        unmatched_timestamps.pop(match_index)
            return validated
        except httpx.TimeoutException as exc:
            raise AIProviderError("OpenRouter vision request timed out.") from exc
        except httpx.HTTPStatusError as exc:
            raise AIProviderError(f"OpenRouter vision request failed (HTTP {exc.response.status_code}).") from exc
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
            if isinstance(exc, AIProviderError):
                raise
            raise AIProviderError("OpenRouter returned an invalid visual-analysis response.") from exc
