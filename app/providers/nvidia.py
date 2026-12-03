import random
import time
from typing import Any

import httpx

from app.providers.base import (
    BaseAIProvider,
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderRequest,
    ProviderResponse,
    ProviderTimeoutError,
    TokenUsage,
)

DEFAULT_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"


class NvidiaProvider(BaseAIProvider):
    """NVIDIA NIM / NVIDIA API Catalog OpenAI-compatible provider."""

    provider_type = "nvidia"

    def __init__(
        self,
        api_key: str,
        base_url: str | None = None,
        timeout_seconds: float = 60.0,
        max_retries: int = 3,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ProviderAuthError("NVIDIA API key is required.")
        self._api_key = api_key
        self._base_url = (base_url or DEFAULT_NVIDIA_BASE_URL).rstrip("/")
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._http_client = http_client

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        if not request.model:
            raise ProviderError("A model identifier must be configured before calling NVIDIA NIM.")

        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.response_format_json:
            payload["response_format"] = {"type": "json_object"}
        if request.extra_params:
            payload.update(request.extra_params)

        url = f"{self._base_url}/chat/completions"
        client = self._http_client or httpx.Client(timeout=self._timeout)
        close_after = self._http_client is None
        last_exc: Exception | None = None

        try:
            for attempt in range(self._max_retries + 1):
                try:
                    resp = client.post(url, headers=self._headers(), json=payload)
                except httpx.TimeoutException as exc:
                    last_exc = ProviderTimeoutError("NVIDIA API request timed out.")
                    if attempt < self._max_retries:
                        self._sleep_backoff(attempt)
                        continue
                    raise last_exc from exc
                except httpx.HTTPError as exc:
                    last_exc = ProviderError(f"Network error contacting NVIDIA API: {type(exc).__name__}")
                    if attempt < self._max_retries:
                        self._sleep_backoff(attempt)
                        continue
                    raise last_exc from exc

                if resp.status_code in (401, 403):
                    raise ProviderAuthError("NVIDIA API rejected the supplied credentials.")

                if resp.status_code == 429:
                    retry_after = self._parse_retry_after(resp.headers.get("Retry-After"))
                    last_exc = ProviderRateLimitError("NVIDIA API rate limit exceeded.", retry_after=retry_after)
                    if attempt < self._max_retries:
                        self._sleep_backoff(attempt, retry_after=retry_after)
                        continue
                    raise last_exc

                if resp.status_code >= 500:
                    last_exc = ProviderError(f"NVIDIA API transient server error (HTTP {resp.status_code}).")
                    if attempt < self._max_retries:
                        self._sleep_backoff(attempt)
                        continue
                    raise last_exc

                if resp.status_code >= 400:
                    raise ProviderError(f"NVIDIA API returned client error (HTTP {resp.status_code}).")

                data = resp.json()
                return self._parse_response(data, fallback_model=request.model)

            raise last_exc or ProviderError("NVIDIA API request failed after retries.")
        finally:
            if close_after:
                client.close()

    def test_connection(self, model: str | None = None) -> dict[str, Any]:
        url = f"{self._base_url}/models"
        client = self._http_client or httpx.Client(timeout=min(self._timeout, 15.0))
        close_after = self._http_client is None
        try:
            resp = client.get(url, headers=self._headers())
            if resp.status_code in (401, 403):
                raise ProviderAuthError("Invalid NVIDIA API credentials.")
            if resp.status_code >= 400:
                raise ProviderError(f"NVIDIA models endpoint returned HTTP {resp.status_code}.")
            body = resp.json()
            models = [m.get("id") for m in body.get("data", []) if isinstance(m, dict) and m.get("id")]
            return {
                "ok": True,
                "provider": self.provider_type,
                "models_available": len(models),
                "model_found": (model in models) if (model and models) else None,
                "sample_models": models[:25],
            }
        finally:
            if close_after:
                client.close()

    @staticmethod
    def _parse_response(data: dict[str, Any], fallback_model: str) -> ProviderResponse:
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError("NVIDIA API returned no completion choices.")
        message = choices[0].get("message") or {}
        content = message.get("content")
        if not isinstance(content, str):
            raise ProviderError("NVIDIA API returned an empty or non-string message content.")
        usage_raw = data.get("usage") or {}
        usage = TokenUsage(
            prompt_tokens=int(usage_raw.get("prompt_tokens", 0)),
            completion_tokens=int(usage_raw.get("completion_tokens", 0)),
            total_tokens=int(usage_raw.get("total_tokens", 0)),
        )
        return ProviderResponse(
            content=content,
            model=str(data.get("model") or fallback_model),
            usage=usage,
            raw_finish_reason=choices[0].get("finish_reason"),
        )

    @staticmethod
    def _parse_retry_after(header_value: str | None) -> float | None:
        if not header_value:
            return None
        try:
            return max(0.0, float(header_value))
        except ValueError:
            return None

    @staticmethod
    def _sleep_backoff(attempt: int, retry_after: float | None = None) -> None:
        if retry_after is not None:
            time.sleep(min(retry_after, 10.0))
        else:
            delay = min(0.5 * (2**attempt) + random.uniform(0.0, 0.25), 8.0)
            time.sleep(delay)
