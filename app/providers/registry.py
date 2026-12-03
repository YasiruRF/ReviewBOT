from typing import Any

import httpx

from app.providers.base import BaseAIProvider, ProviderError
from app.providers.nvidia import NvidiaProvider

_REGISTRY: dict[str, type[BaseAIProvider]] = {
    "nvidia": NvidiaProvider,
}


def register_provider(provider_type: str, cls: type[BaseAIProvider]) -> None:
    _REGISTRY[provider_type.lower().strip()] = cls


def supported_providers() -> list[str]:
    return sorted(_REGISTRY.keys())


def create_provider(
    provider_type: str,
    api_key: str,
    base_url: str | None = None,
    timeout_seconds: float = 60.0,
    max_retries: int = 3,
    http_client: httpx.Client | None = None,
    **kwargs: Any,
) -> BaseAIProvider:
    key = provider_type.lower().strip()
    cls = _REGISTRY.get(key)
    if cls is None:
        raise ProviderError(
            f"Unsupported AI provider '{provider_type}'. Supported: {', '.join(supported_providers())}."
        )
    return cls(
        api_key=api_key,
        base_url=base_url,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        http_client=http_client,
        **kwargs,
    )
