"""Stable contract for optional, provider-specific AI integrations."""
from abc import ABC, abstractmethod
from typing import TypeVar

from pydantic import BaseModel

OutputModel = TypeVar("OutputModel", bound=BaseModel)


class AIProviderError(RuntimeError):
    """A provider failed or returned data that could not be trusted."""


class AIProvider(ABC):
    """Provider-neutral structured-output interface.

    Implementations must validate remote output against response_model and
    must not persist project data, start renders, or silently retry indefinitely.
    """

    name: str

    @abstractmethod
    async def generate_structured(
        self,
        *,
        task: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[OutputModel],
    ) -> OutputModel:
        """Return a validated instance of the requested Pydantic model."""
        raise NotImplementedError

    async def close(self) -> None:
        """Release provider resources; providers without resources need no override."""
        return None
