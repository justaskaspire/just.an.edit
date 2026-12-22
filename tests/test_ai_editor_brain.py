import asyncio

from ai.editor_brain import AIEditingBrain
from core.config import Settings
import ai.editor_brain as module


class FakeAdapter:
    async def generate_structured(self, *, task, system_prompt, user_prompt, response_model):
        assert "private-name.mp4" not in user_prompt
        assert "filename" not in user_prompt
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
        }],
    ))
    assert provider == "openrouter"
    assert intent.original_instruction == "Make my private clip cinematic"
    assert intent.style == "cinematic"
    assert intent.pace.value == "slow"
