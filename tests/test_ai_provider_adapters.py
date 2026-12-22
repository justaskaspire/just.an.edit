import asyncio
import json

import httpx
import pytest
from pydantic import BaseModel

from ai.providers.base import AIProviderError
from ai.providers.gemini import GeminiProvider
from ai.providers.groq import GroqProvider
from ai.providers.openrouter_text import OpenRouterTextProvider


class Result(BaseModel):
    answer: str


class FakeResponse:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = body or {"choices": [{"message": {"content": json.dumps({"answer": "ok"})}}]}

    def json(self):
        return self._body


def patch_client(monkeypatch, captured, response=None):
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
            return response or FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)


def test_groq_requires_explicit_free_account_and_model_approval():
    with pytest.raises(ValueError):
        GroqProvider(api_key="key", model="openai/gpt-oss-20b")
    with pytest.raises(ValueError):
        GroqProvider(
            api_key="key", model="openai/gpt-oss-20b",
            free_plan_confirmed=True, approved_model_ids={"openai/gpt-oss-20b"},
            paid_billing_enabled=True,
        )
    provider = GroqProvider(
        api_key="key", model="openai/gpt-oss-20b",
        free_plan_confirmed=True, approved_model_ids={"openai/gpt-oss-20b"},
    )
    assert provider.model == "openai/gpt-oss-20b"


def test_groq_structured_request_and_quota_stop(monkeypatch):
    captured = {}
    patch_client(monkeypatch, captured)
    provider = GroqProvider(
        api_key="secret", model="openai/gpt-oss-20b",
        free_plan_confirmed=True, approved_model_ids={"openai/gpt-oss-20b"},
    )
    result = asyncio.run(provider.generate_structured(
        task="plan", system_prompt="system", user_prompt="user", response_model=Result,
    ))
    assert result.answer == "ok"
    assert captured["endpoint"] == GroqProvider.endpoint
    assert captured["payload"]["response_format"] == {"type": "json_object"}
    captured = {}
    patch_client(monkeypatch, captured, FakeResponse(429, {"error": {"message": "rate limit"}}))
    with pytest.raises(AIProviderError):
        asyncio.run(provider.generate_structured(
            task="plan", system_prompt="system", user_prompt="user", response_model=Result,
        ))


def test_gemini_requires_free_project_and_exact_approved_model():
    with pytest.raises(ValueError):
        GeminiProvider(api_key="key")
    with pytest.raises(ValueError):
        GeminiProvider(
            api_key="key", model="gemini-3.6-flash",
            free_tier_confirmed=True, approved_model_ids={"gemini-3.6-flash"}, allow_google_data_use=True,
            paid_billing_enabled=True,
        )
    provider = GeminiProvider(
        api_key="key", model="gemini-3.6-flash",
        free_tier_confirmed=True, approved_model_ids={"gemini-3.6-flash"},
        allow_google_data_use=True,
    )
    assert provider.model == "gemini-3.6-flash"


def test_gemini_structured_request(monkeypatch):
    captured = {}
    patch_client(monkeypatch, captured, FakeResponse(body={
        "candidates": [{"content": {"parts": [{"text": '{"answer":"gemini"}'}]}}]
    }))
    provider = GeminiProvider(
        api_key="secret", model="gemini-3.6-flash",
        free_tier_confirmed=True, approved_model_ids={"gemini-3.6-flash"},
        allow_google_data_use=True,
    )
    result = asyncio.run(provider.generate_structured(
        task="plan", system_prompt="system", user_prompt="user", response_model=Result,
    ))
    assert result.answer == "gemini"
    assert captured["endpoint"].endswith("/gemini-3.6-flash:generateContent")
    assert captured["payload"]["generationConfig"]["responseMimeType"] == "application/json"
    assert captured["headers"]["x-goog-api-key"] == "secret"


def test_openrouter_text_rejects_paid_routes_and_accepts_free_routes():
    with pytest.raises(ValueError):
        OpenRouterTextProvider(api_key="key", model="openai/model")
    assert OpenRouterTextProvider(api_key="key").model == "openrouter/free"
    assert OpenRouterTextProvider(api_key="key", model="google/gemma:free").model == "google/gemma:free"


def test_openrouter_text_sends_structured_request(monkeypatch):
    captured = {}
    patch_client(monkeypatch, captured)
    provider = OpenRouterTextProvider(api_key="secret")
    result = asyncio.run(provider.generate_structured(
        task="plan", system_prompt="system", user_prompt="user", response_model=Result,
    ))
    assert result.answer == "ok"
    assert captured["endpoint"] == OpenRouterTextProvider.endpoint
    assert captured["payload"]["model"] == "openrouter/free"
