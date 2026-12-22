"""OpenRouter text adapter restricted to its explicit free routes."""
from __future__ import annotations

from ai.providers.free_policy import is_zero_cost_eligible
from ai.providers.openai_compatible import OpenAICompatibleTextProvider


class OpenRouterTextProvider(OpenAICompatibleTextProvider):
    name = "openrouter"
    provider_label = "OpenRouter"
    endpoint = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "openrouter/free",
        timeout_seconds: float = 30,
    ) -> None:
        if not is_zero_cost_eligible("openrouter", model):
            raise ValueError("Only OpenRouter free model routes are permitted.")
        super().__init__(api_key=api_key, model=model, timeout_seconds=timeout_seconds)
