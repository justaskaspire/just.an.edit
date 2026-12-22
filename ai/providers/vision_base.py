"""Provider-neutral contract for optional image-understanding providers."""
from abc import ABC, abstractmethod
from typing import TypeVar

from pydantic import BaseModel

from ai.keyframe_extractor import KeyframeThumbnail

VisionOutput = TypeVar("VisionOutput", bound=BaseModel)


class VisionAIProvider(ABC):
    """Analyze explicitly supplied thumbnails; implementations must not persist media."""

    name: str

    @abstractmethod
    async def analyze_frames(
        self,
        *,
        instruction: str,
        frames: list[KeyframeThumbnail],
        response_model: type[VisionOutput],
    ) -> VisionOutput:
        """Return validated visual analysis for the supplied frames."""
        raise NotImplementedError
