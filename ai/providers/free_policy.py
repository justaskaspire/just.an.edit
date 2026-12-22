"""Fail-closed checks for the project's strict zero-cost AI policy."""
from __future__ import annotations

from ai.providers.catalog import FreeAccessStatus, get_provider_offer


# Explicit Cloudflare Workers Free model allowlist, based on the official
# July 28, 2026 changelog. Unknown models fail closed until reviewed.
CLOUDFLARE_FREE_MODELS = frozenset({
    "@cf/zai-org/glm-4.7-flash",
    "@cf/google/gemma-4-26b-a4b-it",
    "@cf/nvidia/nemotron-3-120b-a12b",
})

# Cloudflare model IDs known by the official pricing page to require paid
# billing. Keep this list explicit and refresh it when the provider docs change.
CLOUDFLARE_PAID_ONLY_MODELS = frozenset({
    "@cf/moonshotai/kimi-k2.6",
    "@cf/moonshotai/kimi-k2.7-code",
    "@cf/zai-org/glm-5.2",
    "@cf/zai-org/glm-5.3",
    "@cf/zai-org/glm-5.3-flash",
    "@cf/deepseek-ai/deepseek-v4-flash-0731",
    "@cf/deepseek-ai/deepseek-v4.1-flash-1017",
    "@cf/deepseek-ai/deepseek-v4.1-flash-1214",
    "@cf/deepseek-ai/deepseek-v4-pro-0813",
    "@cf/thinkingmachines/inkling-2-small",
})


def is_zero_cost_eligible(
    provider_id: str,
    model_id: str,
    *,
    account_free_tier_confirmed: bool = False,
    billing_enabled: bool = False,
    approved_model_ids: frozenset[str] | set[str] | None = None,
) -> bool:
    """Return True only when the selected route is demonstrably zero-cost.

    This function does not make network requests or infer account eligibility.
    Unknown providers and models fail closed.
    """
    offer = get_provider_offer(provider_id)
    if offer is None or offer.status is FreeAccessStatus.EXCLUDED:
        return False
    model = model_id.strip()
    if not model or billing_enabled:
        return False

    provider = offer.provider_id
    if provider == "openrouter":
        return model == "openrouter/free" or model.endswith(":free")
    if provider == "cloudflare_workers_ai":
        return (
            account_free_tier_confirmed
            and model in CLOUDFLARE_FREE_MODELS
            and model not in CLOUDFLARE_PAID_ONLY_MODELS
        )
    if provider in {"groq", "google_gemini"}:
        # A Free-tier confirmation alone is insufficient: the exact model must
        # also be explicitly approved for this account and task.
        return account_free_tier_confirmed and approved_model_ids is not None and model in approved_model_ids
    return False
