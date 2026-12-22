from ai.providers.catalog import (
    Capability,
    FreeAccessStatus,
    PROVIDER_CATALOG,
    get_provider_offer,
    routable_free_offers,
)
from ai.providers.free_policy import (
    CLOUDFLARE_FREE_MODELS,
    CLOUDFLARE_PAID_ONLY_MODELS,
    is_zero_cost_eligible,
)


def test_catalogue_has_unique_provider_ids_and_explicit_statuses():
    ids = [offer.provider_id for offer in PROVIDER_CATALOG]
    assert len(ids) == len(set(ids))
    assert all(isinstance(offer.status, FreeAccessStatus) for offer in PROVIDER_CATALOG)


def test_only_verified_providers_are_routable_by_default():
    providers = {offer.provider_id for offer in routable_free_offers()}
    assert providers == {"cloudflare_workers_ai", "openrouter"}
    assert "groq" not in providers
    assert "google_gemini" not in providers


def test_conditional_providers_require_explicit_account_confirmation():
    assert not is_zero_cost_eligible("groq", "openai/gpt-oss-20b")
    assert not is_zero_cost_eligible(
        "groq", "openai/gpt-oss-20b", account_free_tier_confirmed=True
    )
    assert is_zero_cost_eligible(
        "groq", "openai/gpt-oss-20b", account_free_tier_confirmed=True,
        approved_model_ids={"openai/gpt-oss-20b"},
    )
    assert not is_zero_cost_eligible(
        "google_gemini", "gemini-flash", account_free_tier_confirmed=False
    )
    assert is_zero_cost_eligible(
        "google_gemini", "gemini-flash", account_free_tier_confirmed=True,
        approved_model_ids={"gemini-flash"},
    )


def test_openrouter_requires_explicit_free_route():
    assert is_zero_cost_eligible("openrouter", "openrouter/free")
    assert is_zero_cost_eligible("openrouter", "google/gemma:free")
    assert not is_zero_cost_eligible("openrouter", "openai/gpt-4o")
    assert not is_zero_cost_eligible("openrouter", "openai/gpt-4o:paid")


def test_cloudflare_rejects_known_paid_only_models():
    assert not is_zero_cost_eligible("cloudflare_workers_ai", "@cf/zai-org/glm-4.7-flash")
    assert is_zero_cost_eligible(
        "cloudflare_workers_ai", "@cf/zai-org/glm-4.7-flash",
        account_free_tier_confirmed=True,
    )
    assert not is_zero_cost_eligible("cloudflare_workers_ai", "@cf/meta/unreviewed-model")
    assert not (CLOUDFLARE_FREE_MODELS & CLOUDFLARE_PAID_ONLY_MODELS)
    for model in CLOUDFLARE_PAID_ONLY_MODELS:
        assert not is_zero_cost_eligible("cloudflare_workers_ai", model)


def test_paid_billing_and_unknown_providers_always_fail_closed():
    assert not is_zero_cost_eligible(
        "cloudflare_workers_ai",
        "@cf/meta/llama-3.1-8b-instruct",
        billing_enabled=True,
        account_free_tier_confirmed=True,
    )
    assert not is_zero_cost_eligible("unknown", "some-model")
    assert not is_zero_cost_eligible("mistral_api", "mistral-large-latest")


def test_catalogue_capabilities_are_typed():
    cloudflare = get_provider_offer("CLOUDFLARE_WORKERS_AI")
    assert cloudflare is not None
    assert cloudflare.capabilities == frozenset({Capability.TEXT})
    assert get_provider_offer("not-a-provider") is None
