"""Groq API adapter restricted to reviewed Free-plan model IDs."""
from __future__ import annotations

from ai.providers.free_policy import is_zero_cost_eligible
from ai.providers.openai_compatible import OpenAICompatibleTextProvider


class GroqProvider(OpenAICompatibleTextProvider):
    name = "groq"
    provider_label = "Groq"
    endpoint = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "openai/gpt-oss-20b",
        free_plan_confirmed: bool = False,
        paid_billing_enabled: bool = False,
        approved_model_ids: frozenset[str] | set[str] | None = None,
        timeout_seconds: float = 30,
    ) -> None:
        if not is_zero_cost_eligible(
            "groq",
            model,
            account_free_tier_confirmed=free_plan_confirmed,
            billing_enabled=paid_billing_enabled,
            approved_model_ids=approved_model_ids,
        ):
            raise ValueError("Groq model/account is not approved for strict $0 Free-plan use.")
        super().__init__(api_key=api_key, model=model, timeout_seconds=timeout_seconds)
