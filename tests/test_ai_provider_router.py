import asyncio

import pytest

from ai.providers.base import AIProviderError
from ai.providers.catalog import Capability
from ai.providers.router import (
    FreeQuotaExceeded,
    ProviderRouteUnavailable,
    ProviderRouter,
    ProviderTarget,
)


class Adapter:
    def __init__(self, name):
        self.name = name


def target(provider, model, capability, **kwargs):
    return ProviderTarget(
        provider_id=provider,
        model_id=model,
        capabilities=frozenset({capability}),
        adapter=Adapter(provider),
        **({"account_free_tier_confirmed": provider == "cloudflare_workers_ai"} | kwargs),
    )


def test_router_returns_only_enabled_free_capability_matches():
    router = ProviderRouter([
        target("openrouter", "openrouter/free", Capability.TEXT),
        target("openrouter", "openai/paid-model", Capability.TEXT),
        target("cloudflare_workers_ai", "@cf/zai-org/glm-4.7-flash", Capability.TEXT),
        target("openrouter", "openrouter/free", Capability.VISION, enabled=False),
    ])
    selected = router.candidates(Capability.TEXT)
    assert [item.provider_id for item in selected] == [
        "openrouter", "cloudflare_workers_ai"
    ]
    assert router.candidates(Capability.VISION) == ()


def test_router_respects_preference_order():
    router = ProviderRouter([
        target("openrouter", "openrouter/free", Capability.TEXT),
        target("cloudflare_workers_ai", "@cf/zai-org/glm-4.7-flash", Capability.TEXT),
    ])
    selected = router.candidates(
        Capability.TEXT, preferred=("cloudflare_workers_ai", "openrouter")
    )
    assert [item.provider_id for item in selected] == [
        "cloudflare_workers_ai", "openrouter"
    ]


def test_conditional_provider_requires_free_tier_and_model_allowlist():
    unverified = target(
        "groq", "model-x", Capability.TEXT,
        account_free_tier_confirmed=True,
    )
    verified = target(
        "groq", "model-x", Capability.TEXT,
        account_free_tier_confirmed=True,
        approved_model_ids=frozenset({"model-x"}),
    )
    assert ProviderRouter([unverified]).candidates(Capability.TEXT) == ()
    assert len(ProviderRouter([verified]).candidates(Capability.TEXT)) == 1


def test_router_never_routes_when_billing_is_enabled_or_provider_disabled():
    paid = target(
        "openrouter", "openrouter/free", Capability.TEXT, billing_enabled=True
    )
    disabled = target(
        "openrouter", "openrouter/free", Capability.TEXT, enabled=False
    )
    assert ProviderRouter([paid, disabled]).candidates(Capability.TEXT) == ()


def test_execute_falls_back_only_for_explicit_unavailable_errors():
    router = ProviderRouter([
        target("openrouter", "openrouter/free", Capability.TEXT),
        target("cloudflare_workers_ai", "@cf/zai-org/glm-4.7-flash", Capability.TEXT),
    ])
    attempted = []

    async def operation(route):
        attempted.append(route.provider_id)
        if route.provider_id == "openrouter":
            raise FreeQuotaExceeded("free quota exhausted")
        return "ok"

    result = asyncio.run(router.execute(Capability.TEXT, operation))
    assert result == "ok"
    assert attempted == ["openrouter", "cloudflare_workers_ai"]


def test_execute_does_not_fallback_on_unknown_or_programming_errors():
    router = ProviderRouter([
        target("openrouter", "openrouter/free", Capability.TEXT),
        target("cloudflare_workers_ai", "@cf/zai-org/glm-4.7-flash", Capability.TEXT),
    ])
    attempted = []

    async def operation(route):
        attempted.append(route.provider_id)
        raise AIProviderError("invalid response")

    with pytest.raises(AIProviderError, match="invalid response"):
        asyncio.run(router.execute(Capability.TEXT, operation))
    assert attempted == ["openrouter"]


def test_execute_reports_when_no_free_route_exists():
    router = ProviderRouter()
    async def operation(route):
        return route.provider_id

    with pytest.raises(AIProviderError, match="No explicitly enabled zero-cost"):
        asyncio.run(router.execute(Capability.TEXT, operation))


def test_route_unavailable_is_an_explicit_fallback_signal():
    assert issubclass(FreeQuotaExceeded, ProviderRouteUnavailable)

def test_execute_falls_back_on_temporary_route_unavailability():
    router = ProviderRouter([
        target("openrouter", "openrouter/free", Capability.TEXT),
        target("cloudflare_workers_ai", "@cf/zai-org/glm-4.7-flash", Capability.TEXT),
    ])
    attempted = []

    async def operation(route):
        attempted.append(route.provider_id)
        if route.provider_id == "openrouter":
            raise ProviderRouteUnavailable("temporary outage")
        return "cloudflare result"

    assert asyncio.run(router.execute(Capability.TEXT, operation)) == "cloudflare result"
    assert attempted == ["openrouter", "cloudflare_workers_ai"]


def test_execute_stops_after_all_free_routes_are_unavailable():
    router = ProviderRouter([
        target("openrouter", "openrouter/free", Capability.TEXT),
        target("cloudflare_workers_ai", "@cf/zai-org/glm-4.7-flash", Capability.TEXT),
    ])
    attempted = []

    async def operation(route):
        attempted.append(route.provider_id)
        raise ProviderRouteUnavailable("temporary outage")

    with pytest.raises(AIProviderError, match="All eligible zero-cost providers were unavailable"):
        asyncio.run(router.execute(Capability.TEXT, operation))
    assert attempted == ["openrouter", "cloudflare_workers_ai"]

def test_execute_does_not_fallback_on_unexpected_exception():
    router = ProviderRouter([
        target("openrouter", "openrouter/free", Capability.TEXT),
        target("cloudflare_workers_ai", "@cf/zai-org/glm-4.7-flash", Capability.TEXT),
    ])
    attempted = []

    async def operation(route):
        attempted.append(route.provider_id)
        raise RuntimeError("unexpected programming failure")

    with pytest.raises(RuntimeError, match="unexpected programming failure"):
        asyncio.run(router.execute(Capability.TEXT, operation))
    assert attempted == ["openrouter"]
