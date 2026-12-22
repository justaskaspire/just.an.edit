import asyncio

from ai.editor_brain import AIEditingBrain
from core.config import Settings
import ai.editor_brain as module


class FakeAdapter:
    async def generate_structured(self, *, task, system_prompt, user_prompt, response_model):
        assert "private-name.mp4" not in user_prompt
        assert "private/storage/key" not in user_prompt
        assert "cHJpdmF0ZS1pbWFnZQ==" not in user_prompt
        assert "filename" not in user_prompt
        assert "storage_key" not in user_prompt
        assert "data_base64" not in user_prompt
        return response_model(
            original_instruction="model changed this",
            style="cinematic",
            pace="slow",
        )


def test_ai_brain_sends_coarse_metadata_and_preserves_user_instruction(monkeypatch):
    class FakeRouter:
        async def execute(self, capability, operation, *, preferred=()):
            class Target:
                provider_id = "openrouter"
                adapter = FakeAdapter()
            return await operation(Target())

    monkeypatch.setattr(module, "build_text_provider_router", lambda settings: FakeRouter())
    intent, provider = asyncio.run(AIEditingBrain().interpret(
        settings=Settings(openrouter_api_key="test-key"),
        instruction="Make my private clip cinematic",
        media_metadata=[{
            "index": 1, "kind": "video", "duration_seconds": 8,
            "width": 1280, "height": 720, "has_audio": True,
            "original_filename": "private-name.mp4",
            "storage_key": "private/storage/key",
            "data_base64": "cHJpdmF0ZS1pbWFnZQ==",
        }],
    ))
    assert provider == "openrouter"
    assert intent.original_instruction == "Make my private clip cinematic"
    assert intent.style == "cinematic"
    assert intent.pace.value == "slow"


def test_ai_brain_rejects_invalid_provider_intent_without_router_fallback(monkeypatch):
    from ai.providers.base import AIProviderError

    class InvalidResult:
        def model_dump(self):
            return {
                "original_instruction": "ignored",
                "style": "x" * 1000,
                "pace": "slow",
            }

    class InvalidAdapter:
        async def generate_structured(self, **kwargs):
            return InvalidResult()

    class FakeRouter:
        async def execute(self, capability, operation, *, preferred=()):
            class Target:
                provider_id = "openrouter"
                adapter = InvalidAdapter()
            return await operation(Target())

    monkeypatch.setattr(module, "build_text_provider_router", lambda settings: FakeRouter())

    try:
        asyncio.run(AIEditingBrain().interpret(
            settings=Settings(openrouter_api_key="test-key"),
            instruction="Make it cinematic",
            media_metadata=[],
        ))
    except AIProviderError as exc:
        assert "invalid editing intent" in str(exc)
    else:
        raise AssertionError("Invalid provider intent must be rejected")
