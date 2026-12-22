"""Shared OpenAI-compatible structured-text transport for free-only providers."""
from __future__ import annotations

import json
import math
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from ai.providers.base import AIProvider, AIProviderError
from ai.providers.router import FreeQuotaExceeded, ProviderRouteUnavailable

OutputModel = TypeVar("OutputModel", bound=BaseModel)


class OpenAICompatibleTextProvider(AIProvider):
    endpoint: str
    provider_label: str

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float = 30,
    ) -> None:
        if not api_key.strip():
            raise ValueError(f"{self.provider_label} API key is required.")
        if not model.strip():
            raise ValueError("A model ID is required.")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0 or timeout_seconds > 60:
            raise ValueError("timeout_seconds must be finite, greater than 0, and at most 60.")
        self.api_key = api_key.strip()
        self.model = model.strip()
        self.timeout_seconds = timeout_seconds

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
                        system_prompt[:6000]
                        + "\nReturn one valid JSON object only, matching this schema: "
                        + json.dumps(schema, separators=(",", ":"))
                    ),
                },
                {"role": "user", "content": f"Task: {task[:200]}\n\n{user_prompt[:12000]}"},
            ],
            "temperature": 0.1,
            "max_tokens": 2048,
            "response_format": {"type": "json_object"},
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(
                    self.endpoint,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                body = self._response_body(response)
                if response.status_code >= 400:
                    self._raise_status(response.status_code, body)
                content = body["choices"][0]["message"]["content"]
                if not isinstance(content, str):
                    raise AIProviderError(f"{self.provider_label} returned non-text output.")
                return response_model.model_validate(self._parse_json(content))
        except httpx.TimeoutException as exc:
            raise ProviderRouteUnavailable(f"{self.provider_label} request timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderRouteUnavailable(f"{self.provider_label} is temporarily unreachable.") from exc
        except (KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
            raise AIProviderError(f"{self.provider_label} returned invalid structured output.") from exc

    @staticmethod
    def _response_body(response: httpx.Response) -> dict:
        try:
            body = response.json()
        except ValueError:
            body = {}
        return body if isinstance(body, dict) else {}

    @staticmethod
    def _parse_json(content: str) -> object:
        value = content.strip()
        if value.startswith("```"):
            lines = value.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            value = "\n".join(lines).strip()
        return json.loads(value)

    def _raise_status(self, status: int, body: dict) -> None:
        message = str(body.get("error", body.get("message", ""))).casefold()
        if status == 429:
            raise FreeQuotaExceeded(f"{self.provider_label} free quota or rate limit reached.")
        if status in {408, 500, 502, 503, 504}:
            raise ProviderRouteUnavailable(f"{self.provider_label} is temporarily unavailable.")
        raise AIProviderError(f"{self.provider_label} request failed (HTTP {status}).")
