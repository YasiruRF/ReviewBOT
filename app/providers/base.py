from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class ProviderError(RuntimeError):
    """Base error for AI provider failures."""


class ProviderAuthError(ProviderError):
    """Raised when provider rejects API credentials."""


class ProviderRateLimitError(ProviderError):
    """Raised when provider rate-limits requests."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ProviderTimeoutError(ProviderError):
    """Raised when provider inference exceeds configured timeout."""


@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass(frozen=True)
class ProviderRequest:
    model: str
    system_prompt: str
    user_prompt: str
    temperature: float = 0.1
    max_tokens: int = 4096
    response_format_json: bool = True
    extra_params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProviderResponse:
    content: str
    model: str
    usage: TokenUsage
    raw_finish_reason: str | None = None


class BaseAIProvider(ABC):
    """Provider-independent interface for external LLM inference."""

    provider_type: str

    @abstractmethod
    def generate(self, request: ProviderRequest) -> ProviderResponse:
        """Send a structured prompt and return normalized text + token usage."""

    @abstractmethod
    def test_connection(self, model: str | None = None) -> dict[str, Any]:
        """Verify credentials and connectivity without modifying state."""
