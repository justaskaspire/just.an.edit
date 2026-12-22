import pytest

from core.config import Settings
from ai.providers.catalog import Capability
from ai.providers.factory import build_text_provider_router


def test_factory_enables_no_provider_without_credentials():
    router = build_text_provider_router(Settings())
    assert router.candidates(Capability.TEXT) == ()


def test_factory_enables_only_explicit_openrouter_free_route():
    settings = Settings(
        openrouter_api_key="test-key",
        openrouter_text_model="openrouter/free",
    )
    routes = build_text_provider_router(settings).candidates(Capability.TEXT)
    assert [route.provider_id for route in routes] == ["openrouter"]


def test_factory_rejects_openrouter_paid_route():
    settings = Settings(
        openrouter_api_key="test-key",
        openrouter_text_model="openai/gpt-4o",
    )
    assert build_text_provider_router(settings).candidates(Capability.TEXT) == ()


def test_factory_requires_groq_free_confirmation_and_exact_model_allowlist():
    base = dict(
        groq_api_key="test-key",
        groq_text_model="openai/gpt-oss-20b",
        groq_approved_model_ids="openai/gpt-oss-20b",
    )
    not_confirmed = Settings(**base)
    assert build_text_provider_router(not_confirmed).candidates(Capability.TEXT) == ()

    confirmed = Settings(**base, groq_free_tier_confirmed=True)
    routes = build_text_provider_router(confirmed).candidates(Capability.TEXT)
    assert [route.provider_id for route in routes] == ["groq"]


def test_factory_requires_gemini_free_confirmation_model_and_data_consent():
    base = dict(
        gemini_api_key="test-key",
        gemini_text_model="gemini-3.8-flash",
        gemini_approved_model_ids="gemini-3.8-flash",
        gemini_free_tier_confirmed=True,
    )
    no_data_consent = Settings(**base)
    assert build_text_provider_router(no_data_consent).candidates(Capability.TEXT) == ()

    consented = Settings(**base, gemini_allow_google_data_use=True)
    routes = build_text_provider_router(consented).candidates(Capability.TEXT)
    assert [route.provider_id for route in routes] == ["google_gemini"]


def test_factory_requires_cloudflare_free_confirmation_and_credentials():
    settings = Settings(
        cloudflare_account_id="account",
        cloudflare_api_token="token",
        cloudflare_free_plan_confirmed=True,
    )
    routes = build_text_provider_router(settings).candidates(Capability.TEXT)
    assert [route.provider_id for route in routes] == ["cloudflare_workers_ai"]


@pytest.mark.parametrize("provider", ["openrouter", "groq", "google_gemini", "cloudflare_workers_ai"])
def test_factory_never_enables_provider_when_paid_billing_flag_is_true(provider):
    values = {
        "openrouter": dict(openrouter_api_key="key", openrouter_paid_billing_enabled=True),
        "groq": dict(groq_api_key="key", groq_free_tier_confirmed=True,
                     groq_text_model="openai/gpt-oss-20b",
                     groq_approved_model_ids="openai/gpt-oss-20b",
                     groq_paid_billing_enabled=True),
        "google_gemini": dict(gemini_api_key="key", gemini_free_tier_confirmed=True,
                              gemini_allow_google_data_use=True,
                              gemini_text_model="gemini-3.8-flash",
                              gemini_approved_model_ids="gemini-3.8-flash",
                              gemini_paid_billing_enabled=True),
        "cloudflare_workers_ai": dict(cloudflare_account_id="id",
                                      cloudflare_api_token="token",
                                      cloudflare_free_plan_confirmed=True,
                                      cloudflare_paid_billing_enabled=True),
    }
    router = build_text_provider_router(Settings(**values[provider]))
    assert all(route.provider_id != provider for route in router.candidates(Capability.TEXT))
