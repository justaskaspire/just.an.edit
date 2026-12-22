"""Build explicitly enabled, zero-cost text routes from application settings.

No provider is enabled merely because its package is installed. Credentials,
account confirmations, model allowlists, and billing flags must all be present.
"""
from __future__ import annotations

from ai.providers.catalog import Capability
from ai.providers.free_policy import is_zero_cost_eligible
from ai.providers.router import ProviderRouter, ProviderTarget
from ai.providers.cloudflare_workers_ai import CloudflareWorkersAIProvider
from ai.providers.gemini import GeminiProvider
from ai.providers.groq import GroqProvider
from ai.providers.openrouter_text import OpenRouterTextProvider


def _model_allowlist(value: str | None) -> frozenset[str]:
    """Parse comma-separated model IDs; empty/missing values approve nothing."""
    if not value:
        return frozenset()
    return frozenset(item.strip() for item in value.split(",") if item.strip())


def build_text_provider_router(settings) -> ProviderRouter:
    """Instantiate only providers whose explicit $0 safety gates are satisfied."""
    targets: list[ProviderTarget] = []

    if (
        settings.openrouter_api_key
        and is_zero_cost_eligible(
            "openrouter", settings.openrouter_text_model,
            billing_enabled=settings.openrouter_paid_billing_enabled,
        )
    ):
        adapter = OpenRouterTextProvider(
            api_key=settings.openrouter_api_key,
            model=settings.openrouter_text_model,
        )
        targets.append(ProviderTarget(
            provider_id="openrouter",
            model_id=settings.openrouter_text_model,
            capabilities=frozenset({Capability.TEXT}),
            adapter=adapter,
            enabled=True,
            billing_enabled=False,
        ))

    groq_models = _model_allowlist(settings.groq_approved_model_ids)
    if (
        settings.groq_api_key
        and settings.groq_free_tier_confirmed
        and not settings.groq_paid_billing_enabled
        and settings.groq_text_model in groq_models
    ):
        adapter = GroqProvider(
            api_key=settings.groq_api_key,
            model=settings.groq_text_model,
            free_plan_confirmed=True,
            paid_billing_enabled=False,
            approved_model_ids=groq_models,
        )
        targets.append(ProviderTarget(
            provider_id="groq",
            model_id=settings.groq_text_model,
            capabilities=frozenset({Capability.TEXT}),
            adapter=adapter,
            account_free_tier_confirmed=True,
            billing_enabled=False,
            approved_model_ids=groq_models,
        ))

    gemini_models = _model_allowlist(settings.gemini_approved_model_ids)
    if (
        settings.gemini_api_key
        and settings.gemini_free_tier_confirmed
        and not settings.gemini_paid_billing_enabled
        and settings.gemini_allow_google_data_use
        and settings.gemini_text_model in gemini_models
    ):
        adapter = GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_text_model,
            free_tier_confirmed=True,
            paid_billing_enabled=False,
            approved_model_ids=gemini_models,
            allow_google_data_use=True,
        )
        targets.append(ProviderTarget(
            provider_id="google_gemini",
            model_id=settings.gemini_text_model,
            capabilities=frozenset({Capability.TEXT}),
            adapter=adapter,
            account_free_tier_confirmed=True,
            billing_enabled=False,
            approved_model_ids=gemini_models,
        ))

    if (
        settings.cloudflare_account_id
        and settings.cloudflare_api_token
        and settings.cloudflare_free_plan_confirmed
        and not settings.cloudflare_paid_billing_enabled
        and is_zero_cost_eligible(
            "cloudflare_workers_ai",
            settings.cloudflare_text_model,
            account_free_tier_confirmed=True,
            billing_enabled=False,
        )
    ):
        adapter = CloudflareWorkersAIProvider(
            account_id=settings.cloudflare_account_id,
            api_token=settings.cloudflare_api_token,
            model=settings.cloudflare_text_model,
            free_plan_confirmed=True,
            paid_billing_enabled=False,
        )
        targets.append(ProviderTarget(
            provider_id="cloudflare_workers_ai",
            model_id=settings.cloudflare_text_model,
            capabilities=frozenset({Capability.TEXT}),
            adapter=adapter,
            account_free_tier_confirmed=True,
            billing_enabled=False,
        ))

    return ProviderRouter(targets)
