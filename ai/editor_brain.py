"""Consent-gated AI intent interpretation with deterministic local planning."""
from __future__ import annotations

from ai.models import EditingIntent
from ai.providers.catalog import Capability
from ai.providers.factory import build_text_provider_router


class AIEditingBrain:
    """Interpret a user's brief through explicitly enabled zero-cost text routes."""

    SYSTEM_PROMPT = (
        "Convert the user's editing request into a conservative structured brief. "
        "Do not invent media contents. Use only supplied technical metadata. "
        "Leave uncertain choices unset and add concise unresolved questions."
    )

    async def interpret(self, *, settings, instruction: str,
                        media_metadata: list[dict],
                        preferred_providers: tuple[str, ...] = ()):
        router = build_text_provider_router(settings)
        metadata_text = "\n".join(
            f"Asset {item['index']}: kind={item['kind']}, "
            f"duration_seconds={item['duration_seconds']}, width={item['width']}, "
            f"height={item['height']}, has_audio={item['has_audio']}"
            for item in media_metadata
        ) or "No media metadata available."

        async def request(target):
            result = await target.adapter.generate_structured(
                task="interpret_editing_instruction",
                system_prompt=self.SYSTEM_PROMPT,
                user_prompt=(
                    f"User instruction:\n{instruction[:4000]}\n\n"
                    f"Technical media metadata (not visual descriptions):\n{metadata_text}"
                ),
                response_model=EditingIntent,
            )
            intent = EditingIntent.model_validate({
                **result.model_dump(),
                "original_instruction": instruction,
            })
            return intent, target.provider_id

        return await router.execute(
            Capability.TEXT, request, preferred=preferred_providers
        )
