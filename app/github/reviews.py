from typing import Any

import httpx

from app.config.settings import Settings
from app.github.authentication import GitHubAppAuth
from app.github.pull_requests import GitHubAPIError


class GitHubReviewPublisher:
    """
    Publishes PR review summaries and inline diff comments via GitHub Reviews API.
    Strictly uses event='COMMENT' (never auto-approves or modifies repo files).
    """

    def __init__(
        self,
        settings: Settings,
        auth: GitHubAppAuth,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = settings.github_api_base_url.rstrip("/")
        self._auth = auth
        self._http_client = http_client

    def publish_review(
        self,
        *,
        installation_id: int,
        repo_full_name: str,
        pr_number: int,
        commit_sha: str,
        summary_body: str,
        inline_comments: list[dict[str, Any]],
    ) -> dict[str, Any]:
        url = f"{self._base_url}/repos/{repo_full_name}/pulls/{pr_number}/reviews"
        headers = self._auth.build_installation_headers(installation_id)
        payload: dict[str, Any] = {
            "commit_id": commit_sha,
            "body": summary_body,
            "event": "COMMENT",
        }
        if inline_comments:
            payload["comments"] = inline_comments

        client = self._http_client or httpx.Client(timeout=20.0)
        close_after = self._http_client is None
        try:
            resp = client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                raise GitHubAPIError(
                    f"Failed to publish GitHub PR review (HTTP {resp.status_code}): {resp.text[:300]}"
                )
            return resp.json()
        finally:
            if close_after:
                client.close()
