"""Explicit provider registry; no provider is enabled implicitly."""
from ai.providers.base import AIProvider


class ProviderRegistry:
    """Register provider instances and resolve them by an explicit name."""

    def __init__(self) -> None:
        self._providers: dict[str, AIProvider] = {}

    def register(self, provider: AIProvider) -> None:
        name = getattr(provider, "name", None)
        if not isinstance(name, str) or not name.strip():
            raise ValueError("AI providers must define a non-empty name.")
        normalized = name.strip().casefold()
        if normalized == "none":
            raise ValueError("The name none is reserved to mean providers are disabled.")
        if normalized in self._providers:
            raise ValueError(f"AI provider {normalized!r} is already registered.")
        self._providers[normalized] = provider

    def get(self, name: str | None) -> AIProvider | None:
        """Return a provider only when one is explicitly requested and registered."""
        if name is None or name.strip().casefold() in {"", "none"}:
            return None
        return self._providers.get(name.strip().casefold())

    def available(self) -> list[str]:
        return sorted(self._providers)
