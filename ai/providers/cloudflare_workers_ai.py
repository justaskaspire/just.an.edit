"""Cloudflare Workers AI text adapter restricted to confirmed free models."""
from __future__ import annotations

import json
import math
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from ai.providers.base import AIProvider, AIProviderError
from ai.providers.free_policy import CLOUDFLARE_FREE_MODELS
from ai.providers.router import FreeQuotaExceeded, ProviderRouteUnavailable

OutputModel = TypeVar("OutputModel", bound=BaseModel)


class CloudflareWorkersAIProvider(AIProvider):
    """Call Workers AI Chat Completions without enabling paid billing.

    This adapter accepts only the project's exact Cloudflare Free model
    allowlist. It never changes plans, adds credits, or retries automatically.
    """

    name = "cloudflare-workers-ai"

    def __init__(
        self,
        *,
        account_id: str,
        api_token: str,
        model: str = "@cf/zai-org/glm-4.7-flash",
        free_plan_confirmed: bool = False,
        paid_billing_enabled: bool = False,
        timeout_seconds: float = 30,
    ) -> None:
        if not account_id.strip() or not api_token.strip():
            raise ValueError("Cloudflare account ID and API token are required.")
        if not free_plan_confirmed or paid_billing_enabled:
            raise ValueError("Confirm the Cloudflare Workers Free plan and disable paid billing first.")
        normalized_model = model.strip()
        if normalized_model not in CLOUDFLARE_FREE_MODELS:
            raise ValueError("Cloudflare model is not on the verified Free model allowlist.")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0 or timeout_seconds > 60:
            raise ValueError("timeout_seconds must be finite, greater than 0, and at most 60.")
        self.account_id = account_id.strip()
        self.api_token = api_token.strip()
        self.model = normalized_model
        self.timeout_seconds = timeout_seconds
        self.endpoint = (
            "https://api.cloudflare.com/client/v4/accounts/"
            f"{self.account_id}/ai/v1/chat/completions"
        )

    async def generate_structured(
        self,
        *,
        task: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[OutputModel],
    ) -> OutputModel:
        schema = response_model.model_json_schema()
        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        system_prompt
                        + "\nReturn one valid JSON object only. Do not use Markdown fences. "
                        + "The JSON must match this schema: "
                        + json.dumps(schema, separators=(",", ":"))
                    ),
                },
                {
                    "role": "user",
                    "content": f"Task: {task[:200]}\n\n{user_prompt[:12000]}",
                },
            ],
            "temperature": 0.1,
            "max_tokens": 2048,
            "options": {"rejectIfBusy": True},
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(
                    self.endpoint,
                    headers={
                        "Authorization": f"Bearer {self.api_token}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                try:
                    body = response.json()
                except ValueError:
                    body = {}
                if response.status_code >= 400:
                    self._raise_provider_error(response.status_code, body)
                content = body["choices"][0]["message"]["content"]
                if not isinstance(content, str):
                    raise AIProviderError("Cloudflare returned a non-text completion.")
                parsed = self._parse_json(content)
                return response_model.model_validate(parsed)
        except httpx.TimeoutException as exc:
            raise ProviderRouteUnavailable("Cloudflare Workers AI request timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderRouteUnavailable("Cloudflare Workers AI is temporarily unreachable.") from exc
        except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValidationError) as exc:
            raise AIProviderError("Cloudflare returned an invalid structured response.") from exc

    @staticmethod
    def _parse_json(content: str) -> object:
        text = content.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        return json.loads(text)

    @staticmethod
    def _raise_provider_error(status_code: int, body: object) -> None:
        errors = body.get("errors", []) if isinstance(body, dict) else []
        codes = {
            str(error.get("code"))
            for error in errors
            if isinstance(error, dict) and error.get("code") is not None
        }
        if "3036" in codes:
            raise FreeQuotaExceeded(
                "Cloudflare Workers AI daily Free allocation is exhausted; no paid upgrade will be attempted."
            )
        if "3040" in codes or status_code in {408, 429} or status_code >= 500:
            raise ProviderRouteUnavailable("Cloudflare Workers AI is temporarily unavailable.")
        if "5035" in codes:
            raise AIProviderError("Cloudflare rejected this model because it requires a paid plan.")
        raise AIProviderError(f"Cloudflare Workers AI request failed (HTTP {status_code}).")
