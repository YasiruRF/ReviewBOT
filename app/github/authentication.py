import time
from dataclasses import dataclass
from datetime import datetime

import httpx
import jwt

from app.config.settings import Settings


class GitHubAuthError(RuntimeError):
    """Raised when GitHub App JWT or installation token acquisition fails."""


@dataclass
class CachedToken:
    token: str
    expires_at_epoch: float


class GitHubAppAuth:
    """Handles GitHub App JWT signing and short-lived installation access tokens."""

    def __init__(self, settings: Settings, http_client: httpx.Client | None = None) -> None:
        self._app_id = settings.github_app_id
        self._private_key_pem = settings.github_private_key_pem
        self._api_base_url = settings.github_api_base_url.rstrip("/")
        self._http_client = http_client
        self._token_cache: dict[int, CachedToken] = {}

    def generate_app_jwt(self, now: int | None = None) -> str:
        if not self._app_id or not self._private_key_pem:
            raise GitHubAuthError("GITHUB_APP_ID and GITHUB_PRIVATE_KEY_PEM must be configured.")
        current = int(time.time()) if now is None else now
        payload = {
            "iat": current - 60,  # clock drift buffer
            "exp": current + 540,  # 9 minutes (GitHub max is 10)
            "iss": str(self._app_id),
        }
        return jwt.encode(payload, self._private_key_pem, algorithm="RS256")

    def get_installation_token(self, installation_id: int) -> str:
        cached = self._token_cache.get(installation_id)
        if cached and cached.expires_at_epoch - time.time() > 60:
            return cached.token

        app_jwt = self.generate_app_jwt()
        url = f"{self._api_base_url}/app/installations/{installation_id}/access_tokens"
        headers = {
            "Authorization": f"Bearer {app_jwt}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

        client = self._http_client or httpx.Client(timeout=15.0)
        close_after = self._http_client is None
        try:
            resp = client.post(url, headers=headers)
            if resp.status_code >= 400:
                raise GitHubAuthError(
                    f"Failed to acquire installation token (HTTP {resp.status_code})."
                )
            data = resp.json()
            token = data["token"]
            expires_at_str = data.get("expires_at")
            if expires_at_str:
                expires_dt = datetime.fromisoformat(expires_at_str.replace("Z", "+00:00"))
                expires_epoch = expires_dt.timestamp()
            else:
                expires_epoch = time.time() + 3000
            self._token_cache[installation_id] = CachedToken(token=token, expires_at_epoch=expires_epoch)
            return token
        finally:
            if close_after:
                client.close()

    def build_installation_headers(self, installation_id: int, accept: str = "application/vnd.github+json") -> dict[str, str]:
        token = self.get_installation_token(installation_id)
        return {
            "Authorization": f"Bearer {token}",
            "Accept": accept,
            "X-GitHub-Api-Version": "2022-11-28",
        }
