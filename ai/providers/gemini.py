"""Google Gemini API adapter restricted to the reviewed Free-tier model allowlist."""
from __future__ import annotations

import json
import math
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from ai.providers.base import AIProvider, AIProviderError
from ai.providers.free_policy import is_zero_cost_eligible
from ai.providers.router import FreeQuotaExceeded, ProviderRouteUnavailable

OutputModel = TypeVar("OutputModel", bound=BaseModel)


class GeminiProvider(AIProvider):
    name = "google_gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-3.8-flash",
        free_tier_confirmed: bool = False,
        paid_billing_enabled: bool = False,
        approved_model_ids: frozenset[str] | set[str] | None = None,
        allow_google_data_use: bool = False,
        timeout_seconds: float = 30,
    ) -> None:
        if not is_zero_cost_eligible(
            "google_gemini",
            model,
            account_free_tier_confirmed=free_tier_confirmed,
            billing_enabled=paid_billing_enabled,
            approved_model_ids=approved_model_ids,
        ):
            raise ValueError("Gemini model/project is not approved for strict $0 Free-tier use.")
        if not allow_google_data_use:
            raise ValueError("Explicitly acknowledge Google Free-tier data-use terms before enabling Gemini.")
        if not api_key.strip():
            raise ValueError("Gemini API key is required.")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0 or timeout_seconds > 60:
            raise ValueError("timeout_seconds must be finite, greater than 0, and at most 60.")
        self.api_key = api_key.strip()
        self.model = model.strip()
        self.timeout_seconds = timeout_seconds
        self.endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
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
        prompt = (
            system_prompt[:6000]
            + "\nReturn one valid JSON object only, matching this schema: "
            + json.dumps(schema, separators=(",", ":"))
            + f"\nTask: {task[:200]}\n\n{user_prompt[:12000]}"
        )
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 2048,
                "responseMimeType": "application/json",
            },
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(
                    self.endpoint,
                    headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                    json=payload,
                )
                try:
                    body = response.json()
                except ValueError:
                    body = {}
                if response.status_code >= 400:
                    self._raise_status(response.status_code, body)
                content = body["candidates"][0]["content"]["parts"][0]["text"]
                if not isinstance(content, str):
                    raise AIProviderError("Gemini returned non-text structured output.")
                return response_model.model_validate(json.loads(content))
        except httpx.TimeoutException as exc:
            raise ProviderRouteUnavailable("Gemini request timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderRouteUnavailable("Gemini is temporarily unreachable.") from exc
        except (KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
            raise AIProviderError("Gemini returned invalid structured output.") from exc

    @staticmethod
    def _raise_status(status: int, body: object) -> None:
        error = body.get("error", {}) if isinstance(body, dict) else {}
        code = str(error.get("status", "")).upper() if isinstance(error, dict) else ""
        if status == 429 or code == "RESOURCE_EXHAUSTED":
            raise FreeQuotaExceeded("Gemini Free-tier quota or rate limit reached.")
        if status in {408, 500, 502, 503, 504} or code in {"UNAVAILABLE", "DEADLINE_EXCEEDED"}:
            raise ProviderRouteUnavailable("Gemini is temporarily unavailable.")
        raise AIProviderError(f"Gemini request failed (HTTP {status}).")
