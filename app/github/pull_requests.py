import base64
import logging
from dataclasses import dataclass
from typing import Any

import httpx

from app.config.settings import Settings
from app.github.authentication import GitHubAppAuth

logger = logging.getLogger(__name__)


class GitHubAPIError(RuntimeError):
    """Raised when a GitHub REST API call fails."""


@dataclass(frozen=True)
class ChangedFile:
    filename: str
    status: str  # added | modified | removed | renamed
    additions: int
    deletions: int
    patch: str


class GitHubPRClient:
    """Read-only GitHub PR & repository content client using installation tokens."""

    def __init__(
        self,
        settings: Settings,
        auth: GitHubAppAuth,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = settings.github_api_base_url.rstrip("/")
        self._auth = auth
        self._http_client = http_client

    def _request(self, method: str, path: str, installation_id: int, **kwargs: Any) -> httpx.Response:
        url = f"{self._base_url}{path}"
        headers = self._auth.build_installation_headers(installation_id)
        if "headers" in kwargs:
            headers.update(kwargs.pop("headers"))

        client = self._http_client or httpx.Client(timeout=20.0)
        close_after = self._http_client is None
        try:
            resp = client.request(method, url, headers=headers, **kwargs)
            remaining = resp.headers.get("X-RateLimit-Remaining")
            if remaining is not None and remaining.isdigit() and int(remaining) < 50:
                logger.warning("GitHub API rate limit running low: remaining=%s", remaining)
            return resp
        finally:
            if close_after:
                client.close()

    def get_pull_request_files(
        self,
        installation_id: int,
        repo_full_name: str,
        pr_number: int,
        max_files: int = 100,
    ) -> list[ChangedFile]:
        files: list[ChangedFile] = []
        page = 1
        while len(files) < max_files:
            resp = self._request(
                "GET",
                f"/repos/{repo_full_name}/pulls/{pr_number}/files",
                installation_id,
                params={"per_page": min(100, max_files - len(files)), "page": page},
            )
            if resp.status_code >= 400:
                raise GitHubAPIError(f"Failed to fetch PR files (HTTP {resp.status_code}).")
            batch = resp.json()
            if not batch:
                break
            for item in batch:
                files.append(
                    ChangedFile(
                        filename=item["filename"],
                        status=item.get("status", "modified"),
                        additions=int(item.get("additions", 0)),
                        deletions=int(item.get("deletions", 0)),
                        patch=item.get("patch") or "",
                    )
                )
            if len(batch) < 100:
                break
            page += 1
        return files[:max_files]

    def get_compare_files(
        self,
        installation_id: int,
        repo_full_name: str,
        base_sha: str,
        head_sha: str,
    ) -> list[ChangedFile]:
        """Fetch incremental diff between two commits (e.g., on PR synchronize)."""
        resp = self._request(
            "GET",
            f"/repos/{repo_full_name}/compare/{base_sha}...{head_sha}",
            installation_id,
        )
        if resp.status_code >= 400:
            raise GitHubAPIError(f"Failed to compare commits (HTTP {resp.status_code}).")
        data = resp.json()
        return [
            ChangedFile(
                filename=item["filename"],
                status=item.get("status", "modified"),
                additions=int(item.get("additions", 0)),
                deletions=int(item.get("deletions", 0)),
                patch=item.get("patch") or "",
            )
            for item in data.get("files", [])
        ]

    def get_file_content(
        self,
        installation_id: int,
        repo_full_name: str,
        file_path: str,
        ref: str,
        max_bytes: int = 200_000,
    ) -> str | None:
        resp = self._request(
            "GET",
            f"/repos/{repo_full_name}/contents/{file_path.lstrip('/')}",
            installation_id,
            params={"ref": ref},
        )
        if resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            logger.warning("Could not fetch content for %s (HTTP %s).", file_path, resp.status_code)
            return None

        data = resp.json()
        if not isinstance(data, dict) or data.get("type") != "file":
            return None
        if int(data.get("size", 0)) > max_bytes:
            return None
        encoded = data.get("content")
        if not encoded:
            return None
        try:
            raw = base64.b64decode(encoded)
            return raw.decode("utf-8", errors="replace")
        except Exception:
            return None
