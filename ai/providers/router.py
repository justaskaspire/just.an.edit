"""Capability-aware provider routing with strict zero-cost eligibility."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, TypeVar

from ai.providers.base import AIProviderError
from ai.providers.catalog import Capability, get_provider_offer
from ai.providers.free_policy import is_zero_cost_eligible

ResultT = TypeVar("ResultT")


class ProviderRouteUnavailable(AIProviderError):
    """A provider cannot serve this request; a free alternative may be tried."""


class FreeQuotaExceeded(ProviderRouteUnavailable):
    """A provider's free allowance is exhausted; never upgrade or pay."""


@dataclass(frozen=True)
class ProviderTarget:
    provider_id: str
    model_id: str
    capabilities: frozenset[Capability]
    adapter: Any
    enabled: bool = True
    account_free_tier_confirmed: bool = False
    billing_enabled: bool = False
    approved_model_ids: frozenset[str] | None = None


class ProviderRouter:
    """Select and execute only explicitly registered, zero-cost provider routes.

    Targets are supplied by application configuration; nothing is discovered,
    enabled, or instantiated implicitly. Paid/unknown models fail closed.
    """

    def __init__(self, targets: list[ProviderTarget] | tuple[ProviderTarget, ...] = ()) -> None:
        self._targets = tuple(targets)

    def candidates(
        self,
        capability: Capability,
        *,
        preferred: tuple[str, ...] = (),
    ) -> tuple[ProviderTarget, ...]:
        """Return eligible targets in preferred order, then configured order."""
        preference = {name.casefold(): index for index, name in enumerate(preferred)}

        def eligible(target: ProviderTarget) -> bool:
            if not target.enabled or capability not in target.capabilities:
                return False
            offer = get_provider_offer(target.provider_id)
            if offer is None or capability not in offer.capabilities:
                return False
            return is_zero_cost_eligible(
                target.provider_id,
                target.model_id,
                account_free_tier_confirmed=target.account_free_tier_confirmed,
                billing_enabled=target.billing_enabled,
                approved_model_ids=target.approved_model_ids,
            )

        matches = [target for target in self._targets if eligible(target)]
        matches.sort(key=lambda target: (
            preference.get(target.provider_id.casefold(), len(preference)),
            self._targets.index(target),
        ))
        return tuple(matches)

    async def execute(
        self,
        capability: Capability,
        operation: Callable[[ProviderTarget], Awaitable[ResultT]],
        *,
        preferred: tuple[str, ...] = (),
    ) -> ResultT:
        """Try eligible free targets; fallback only on an explicit safe error.

        Generic AIProviderError failures are surfaced immediately because they
        may represent invalid output or a programming error. Adapters should
        raise ProviderRouteUnavailable/FreeQuotaExceeded only for safe fallback.
        """
        candidates = self.candidates(capability, preferred=preferred)
        if not candidates:
            raise AIProviderError(
                f"No explicitly enabled zero-cost provider supports {capability.value}."
            )

        last_error: ProviderRouteUnavailable | None = None
        for target in candidates:
            try:
                return await operation(target)
            except ProviderRouteUnavailable as exc:
                last_error = exc
                continue
        raise AIProviderError(
            f"All eligible zero-cost providers were unavailable for {capability.value}."
        ) from last_error
