import asyncio
import json

import httpx
import pytest
from pydantic import BaseModel, Field

from ai.providers.base import AIProviderError
from ai.providers.router import FreeQuotaExceeded, ProviderRouteUnavailable
from ai.providers.cloudflare_workers_ai import CloudflareWorkersAIProvider


class Plan(BaseModel):
    summary: str = Field(min_length=1)


def test_cloudflare_adapter_rejects_unverified_models_and_bad_config():
    with pytest.raises(ValueError):
        CloudflareWorkersAIProvider(account_id="id", api_token="token", model="@cf/meta/unreviewed", free_plan_confirmed=True)
    with pytest.raises(ValueError):
        CloudflareWorkersAIProvider(account_id="", api_token="token", free_plan_confirmed=True)
    with pytest.raises(ValueError):
        CloudflareWorkersAIProvider(account_id="id", api_token="token", free_plan_confirmed=True, timeout_seconds=90)
    with pytest.raises(ValueError):
        CloudflareWorkersAIProvider(account_id="id", api_token="token", free_plan_confirmed=True, timeout_seconds=float("nan"))


def test_cloudflare_adapter_posts_to_openai_compatible_endpoint_and_validates(monkeypatch):
    captured = {}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": json.dumps({"summary": "A calm montage"})}}]}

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
    provider = CloudflareWorkersAIProvider(account_id="account", api_token="secret", free_plan_confirmed=True)
    result = asyncio.run(provider.generate_structured(
        task="edit_plan",
        system_prompt="You are an editor.",
        user_prompt="Make a calm montage.",
        response_model=Plan,
    ))
    assert result.summary == "A calm montage"
    assert captured["endpoint"].endswith("/accounts/account/ai/v1/chat/completions")
    assert captured["headers"]["Authorization"] == "Bearer secret"
    assert captured["payload"]["model"] == "@cf/zai-org/glm-4.7-flash"
    assert captured["payload"]["options"]["rejectIfBusy"] is True
    assert "JSON object only" in captured["payload"]["messages"][0]["content"]


@pytest.mark.parametrize(
    ("status", "code", "expected"),
    [
        (429, 3036, FreeQuotaExceeded),
        (429, 3040, ProviderRouteUnavailable),
        (503, None, ProviderRouteUnavailable),
        (403, 5035, AIProviderError),
        (401, None, AIProviderError),
    ],
)
def test_cloudflare_error_mapping(monkeypatch, status, code, expected):
    class FakeResponse:
        status_code = status

        def json(self):
            errors = [{"code": code}] if code is not None else []
            return {"errors": errors}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    provider = CloudflareWorkersAIProvider(account_id="account", api_token="secret", free_plan_confirmed=True)
    with pytest.raises(expected):
        asyncio.run(provider.generate_structured(
            task="plan",
            system_prompt="system",
            user_prompt="user",
            response_model=Plan,
        ))


def test_cloudflare_adapter_surfaces_invalid_json_without_fallback(monkeypatch):
    class FakeResponse:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "not json"}}]}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    provider = CloudflareWorkersAIProvider(account_id="account", api_token="secret", free_plan_confirmed=True)
    with pytest.raises(AIProviderError, match="invalid structured response"):
        asyncio.run(provider.generate_structured(
            task="plan",
            system_prompt="system",
            user_prompt="user",
            response_model=Plan,
        ))


def test_cloudflare_adapter_requires_confirmed_free_plan_and_no_paid_billing():
    with pytest.raises(ValueError, match="Confirm the Cloudflare Workers Free plan"):
        CloudflareWorkersAIProvider(account_id="id", api_token="token")
    with pytest.raises(ValueError, match="Confirm the Cloudflare Workers Free plan"):
        CloudflareWorkersAIProvider(
            account_id="id", api_token="token",
            free_plan_confirmed=True, paid_billing_enabled=True,
        )
