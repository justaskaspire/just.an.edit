"""Curated catalogue of AI providers under the project's strict $0 policy.

This is policy metadata, not a claim that an account has access. Provider terms,
model availability, quotas, and regional eligibility must be rechecked before use.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class FreeAccessStatus(str, Enum):
    VERIFIED_FREE_ALLOWANCE = "verified_free_allowance"
    CONDITIONAL_ACCOUNT_ELIGIBILITY = "conditional_account_eligibility"
    EXCLUDED = "excluded"


class Capability(str, Enum):
    TEXT = "text"
    VISION = "vision"
    SPEECH_TO_TEXT = "speech_to_text"
    TEXT_TO_SPEECH = "text_to_speech"
    EMBEDDINGS = "embeddings"


@dataclass(frozen=True)
class ProviderOffer:
    provider_id: str
    display_name: str
    status: FreeAccessStatus
    capabilities: frozenset[Capability]
    payment_method_required_for_free_use: bool | None
    hard_stop_at_free_limit: bool
    notes: str
    official_docs: tuple[str, ...]


# Keep the list conservative. "Conditional" entries are not automatically
# eligible for routing until the user's account/model eligibility is checked.
PROVIDER_CATALOG: tuple[ProviderOffer, ...] = (
    ProviderOffer(
        provider_id="cloudflare_workers_ai",
        display_name="Cloudflare Workers AI",
        status=FreeAccessStatus.VERIFIED_FREE_ALLOWANCE,
        capabilities=frozenset({Capability.TEXT}),
        payment_method_required_for_free_use=None,
        hard_stop_at_free_limit=True,
        notes=(
            "Workers Free includes 10,000 Neurons/day; requests beyond the "
            "allowance fail on Free. Cloudflare's pricing docs do not establish "
            "whether every account can activate this without a payment method, "
            "so the user must confirm card-free Free-plan access. The current "
            "adapter allowlist contains three Free text models only."
        ),
        official_docs=(
            "https://developers.cloudflare.com/workers-ai/platform/pricing/",
            "https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/",
        ),
    ),
    ProviderOffer(
        provider_id="openrouter",
        display_name="OpenRouter",
        status=FreeAccessStatus.VERIFIED_FREE_ALLOWANCE,
        capabilities=frozenset({Capability.TEXT, Capability.VISION}),
        payment_method_required_for_free_use=False,
        hard_stop_at_free_limit=True,
        notes=(
            "Only openrouter/free or explicit :free model routes are allowed. "
            "Free model availability and account rate limits can change."
        ),
        official_docs=("https://openrouter.ai/docs/faq", "https://openrouter.ai/docs/features/multimodal/images"),
    ),
    ProviderOffer(
        provider_id="groq",
        display_name="Groq",
        status=FreeAccessStatus.CONDITIONAL_ACCOUNT_ELIGIBILITY,
        capabilities=frozenset({
            Capability.TEXT, Capability.VISION, Capability.SPEECH_TO_TEXT,
        }),
        payment_method_required_for_free_use=None,
        hard_stop_at_free_limit=True,
        notes=(
            "Groq publishes separate Free Plan Limits and Developer Plan Limits. "
            "Exact model limits are account-specific. Public docs explain that "
            "upgrading requires a payment method but do not fully establish card-free "
            "eligibility for every account; confirm the account remains on Free. "
            "Never upgrade to Developer/pay-as-you-go."
        ),
        official_docs=("https://console.groq.com/docs/rate-limits", "https://console.groq.com/docs/billing-faqs"),
    ),
    ProviderOffer(
        provider_id="google_gemini",
        display_name="Google Gemini API",
        status=FreeAccessStatus.CONDITIONAL_ACCOUNT_ELIGIBILITY,
        capabilities=frozenset({Capability.TEXT, Capability.VISION}),
        payment_method_required_for_free_use=False,
        hard_stop_at_free_limit=True,
        notes=(
            "Unpaid Free Tier exists for eligible projects, but eligibility and "
            "model quotas vary and may be unavailable. Do not link Cloud Billing "
            "or use a paid tier. Check the exact model's live Free Tier quota."
        ),
        official_docs=("https://ai.google.dev/gemini-api/docs/pricing", "https://ai.google.dev/gemini-api/docs/rate-limits"),
    ),
    ProviderOffer(
        provider_id="mistral_api",
        display_name="Mistral API",
        status=FreeAccessStatus.EXCLUDED,
        capabilities=frozenset({Capability.TEXT, Capability.VISION, Capability.SPEECH_TO_TEXT}),
        payment_method_required_for_free_use=True,
        hard_stop_at_free_limit=False,
        notes="Excluded: current Free mode does not provide API usage; API access requires paid API billing.",
        official_docs=("https://help.mistral.ai/en/articles/347622-what-is-the-difference-between-free-and-paid-plans",),
    ),
    ProviderOffer(
        provider_id="huggingface_inference",
        display_name="Hugging Face Inference Providers",
        status=FreeAccessStatus.EXCLUDED,
        capabilities=frozenset({
            Capability.TEXT, Capability.VISION, Capability.SPEECH_TO_TEXT,
            Capability.TEXT_TO_SPEECH, Capability.EMBEDDINGS,
        }),
        payment_method_required_for_free_use=None,
        hard_stop_at_free_limit=False,
        notes=(
            "Excluded from automatic use: monthly credits are limited and "
            "additional usage can become pay-as-you-go."
        ),
        official_docs=("https://huggingface.co/docs/inference-providers/pricing",),
    ),
)


def get_provider_offer(provider_id: str) -> ProviderOffer | None:
    normalized = provider_id.strip().casefold()
    return next((offer for offer in PROVIDER_CATALOG if offer.provider_id == normalized), None)


def routable_free_offers(*, include_conditional: bool = False) -> tuple[ProviderOffer, ...]:
    """Return providers that can be considered without ever selecting paid access.

    Conditional offers are excluded by default until account eligibility has
    been checked outside the application.
    """
    allowed = {FreeAccessStatus.VERIFIED_FREE_ALLOWANCE}
    if include_conditional:
        allowed.add(FreeAccessStatus.CONDITIONAL_ACCOUNT_ELIGIBILITY)
    return tuple(offer for offer in PROVIDER_CATALOG if offer.status in allowed)
