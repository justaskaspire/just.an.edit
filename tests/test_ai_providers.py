import asyncio

import pytest
from pydantic import BaseModel

from ai.providers import AIProvider, ProviderRegistry


class Result(BaseModel):
    answer: str


class FakeProvider(AIProvider):
    name = "fake"

    async def generate_structured(
        self, *, task, system_prompt, user_prompt, response_model
    ):
        return response_model.model_validate({"answer": "ok"})


def test_provider_registry_is_disabled_by_default():
    registry = ProviderRegistry()
    assert registry.get(None) is None
    assert registry.get("none") is None
    assert registry.available() == []


def test_provider_registry_requires_explicit_registration():
    registry = ProviderRegistry()
    provider = FakeProvider()
    registry.register(provider)
    assert registry.get("FAKE") is provider
    assert registry.available() == ["fake"]
    assert registry.get("unknown") is None


def test_provider_registry_rejects_duplicate_and_reserved_names():
    registry = ProviderRegistry()
    registry.register(FakeProvider())
    with pytest.raises(ValueError, match="already registered"):
        registry.register(FakeProvider())

    class ReservedProvider(FakeProvider):
        name = "none"

    with pytest.raises(ValueError, match="reserved"):
        registry.register(ReservedProvider())


def test_provider_interface_returns_validated_structured_output():
    result = asyncio.run(FakeProvider().generate_structured(
        task="test", system_prompt="system", user_prompt="user",
        response_model=Result,
    ))
    assert isinstance(result, Result)
    assert result.answer == "ok"
