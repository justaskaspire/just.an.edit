import asyncio
import json

import httpx
import pytest
from pydantic import BaseModel, Field

from ai.providers.base import AIProviderError
from ai.providers.gemini import GeminiProvider
from ai.providers.groq import GroqProvider
from ai.providers.openrouter_text import OpenRouterTextProvider
from ai.providers.router import FreeQuotaExceeded, ProviderRouteUnavailable


class Plan(BaseModel):
    summary: str = Field(min_length=1)


def groq_provider(**kwargs):
    return GroqProvider(
        api_key="secret",
        free_plan_confirmed=True,
        approved_model_ids=frozenset({"openai/gpt-oss-20b"}),
        **kwargs,
    )


def gemini_provider(**kwargs):
    return GeminiProvider(
        api_key="secret",
        free_tier_confirmed=True,
        approved_model_ids=frozenset({"gemini-3.8-flash"}),
        allow_google_data_use=True,
        **kwargs,
    )


@pytest.mark.parametrize("factory", [
    lambda: GroqProvider(api_key="secret", model="paid/model"),
    lambda: GroqProvider(api_key="secret"),
    lambda: GroqProvider(api_key="secret", model="openai/gpt-oss-20b",
                         free_plan_confirmed=True, paid_billing_enabled=True,
                         approved_model_ids={"openai/gpt-oss-20b"}),
    lambda: GeminiProvider(api_key="secret", model="gemini-paid-model"),
    lambda: GeminiProvider(api_key="secret"),
    lambda: GeminiProvider(api_key="secret", model="gemini-3.8-flash",
                           free_tier_confirmed=True, paid_billing_enabled=True,
                           approved_model_ids={"gemini-3.8-flash"}),
    lambda: OpenRouterTextProvider(api_key="secret", model="openai/paid-model"),
    lambda: groq_provider(timeout_seconds=float("nan")),
    lambda: gemini_provider(timeout_seconds=float("nan")),
    lambda: OpenRouterTextProvider(api_key="secret", timeout_seconds=float("nan")),
])
def test_adapters_reject_unapproved_or_paid_routes(factory):
    with pytest.raises(ValueError):
        factory()


def test_openrouter_text_adapter_accepts_only_free_routes():
    assert OpenRouterTextProvider(api_key="secret").model == "openrouter/free"
    assert OpenRouterTextProvider(api_key="secret", model="google/gemma:free").model == "google/gemma:free"


@pytest.mark.parametrize("factory,expected_endpoint,expected_model", [
    (lambda: groq_provider(), "https://api.groq.com/openai/v1/chat/completions", "openai/gpt-oss-20b"),
    (lambda: OpenRouterTextProvider(api_key="secret"), "https://openrouter.ai/api/v1/chat/completions", "openrouter/free"),
])
def test_openai_compatible_adapters_send_validated_structured_requests(
    monkeypatch, factory, expected_endpoint, expected_model
):
    captured = {}

    class FakeResponse:
        status_code = 200
        def json(self):
            return {"choices": [{"message": {"content": json.dumps({"summary": "A polished montage"})}}]}

    class FakeClient:
        def __init__(self, **kwargs):
            captured["timeout"] = kwargs["timeout"]
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return None
        async def post(self, endpoint, **kwargs):
            captured["endpoint"] = endpoint
            captured["headers"] = kwargs["headers"]
            captured["payload"] = kwargs["json"]
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    result = asyncio.run(factory().generate_structured(
        task="plan", system_prompt="You are an editor.",
        user_prompt="Make a polished montage.", response_model=Plan,
    ))
    assert result.summary == "A polished montage"
    assert captured["endpoint"] == expected_endpoint
    assert captured["payload"]["model"] == expected_model
    assert captured["payload"]["response_format"] == {"type": "json_object"}


def test_gemini_adapter_sends_free_model_request_and_validates(monkeypatch):
    captured = {}

    class FakeResponse:
        status_code = 200
        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": '{"summary":"A calm edit"}'}]}}]}

    class FakeClient:
        def __init__(self, **kwargs):
            captured["timeout"] = kwargs["timeout"]
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return None
        async def post(self, endpoint, **kwargs):
            captured["endpoint"] = endpoint
            captured["headers"] = kwargs["headers"]
            captured["payload"] = kwargs["json"]
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    result = asyncio.run(gemini_provider().generate_structured(
        task="plan", system_prompt="You are an editor.",
        user_prompt="Make a calm edit.", response_model=Plan,
    ))
    assert result.summary == "A calm edit"
    assert captured["endpoint"].endswith("/models/gemini-3.8-flash:generateContent")
    assert captured["headers"]["x-goog-api-key"] == "secret"
    assert captured["payload"]["generationConfig"]["responseMimeType"] == "application/json"


@pytest.mark.parametrize("factory,expected", [
    (lambda: groq_provider(), FreeQuotaExceeded),
    (lambda: OpenRouterTextProvider(api_key="secret"), FreeQuotaExceeded),
    (lambda: gemini_provider(), FreeQuotaExceeded),
])
def test_429_is_safe_free_quota_fallback(monkeypatch, factory, expected):
    class FakeResponse:
        status_code = 429
        def json(self):
            return {"error": {"status": "RESOURCE_EXHAUSTED"}}
    class FakeClient:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def post(self, *args, **kwargs): return FakeResponse()
    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    with pytest.raises(expected):
        asyncio.run(factory().generate_structured(
            task="plan", system_prompt="system", user_prompt="user", response_model=Plan,
        ))


def test_gemini_rejects_paid_billing_even_with_free_model():
    with pytest.raises(ValueError):
        GeminiProvider(
            api_key="secret", model="gemini-3.8-flash",
            free_tier_confirmed=True, paid_billing_enabled=True,
            approved_model_ids={"gemini-3.8-flash"},
        )


def test_openai_compatible_adapter_rejects_invalid_structured_output(monkeypatch):
    class FakeResponse:
        status_code = 200
        def json(self):
            return {"choices": [{"message": {"content": "not json"}}]}
    class FakeClient:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def post(self, *args, **kwargs): return FakeResponse()
    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    with pytest.raises(AIProviderError, match="invalid structured output"):
        asyncio.run(OpenRouterTextProvider(api_key="secret").generate_structured(
            task="plan", system_prompt="system", user_prompt="user", response_model=Plan,
        ))
