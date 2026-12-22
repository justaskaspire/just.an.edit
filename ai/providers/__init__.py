"""Provider adapters for optional AI services."""

from ai.providers.base import AIProvider, AIProviderError
from ai.providers.registry import ProviderRegistry
from ai.providers.catalog import Capability, FreeAccessStatus, ProviderOffer, PROVIDER_CATALOG, get_provider_offer, routable_free_offers
from ai.providers.free_policy import is_zero_cost_eligible
from ai.providers.router import FreeQuotaExceeded, ProviderRouteUnavailable, ProviderRouter, ProviderTarget
from ai.providers.vision_base import VisionAIProvider
from ai.providers.openrouter_vision import OpenRouterVisionProvider
from ai.providers.cloudflare_workers_ai import CloudflareWorkersAIProvider
from ai.providers.groq import GroqProvider
from ai.providers.gemini import GeminiProvider
from ai.providers.openrouter_text import OpenRouterTextProvider
from ai.providers.factory import build_text_provider_router

__all__ = [
    "AIProvider",
    "AIProviderError",
    "ProviderRegistry",
    "VisionAIProvider",
    "OpenRouterVisionProvider",
    "CloudflareWorkersAIProvider",
    "GroqProvider",
    "GeminiProvider",
    "OpenRouterTextProvider",
    "build_text_provider_router",
    "Capability",
    "FreeAccessStatus",
    "ProviderOffer",
    "PROVIDER_CATALOG",
    "get_provider_offer",
    "routable_free_offers",
    "is_zero_cost_eligible",
    "ProviderRouter",
    "ProviderTarget",
    "ProviderRouteUnavailable",
    "FreeQuotaExceeded",
]
