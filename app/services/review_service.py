import logging
import time
from collections import defaultdict
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from app.config.settings import Settings
from app.engine.config import ConfigValidationError, parse_reviewbot_yaml
from app.engine.orchestrator import ReviewOrchestrator
from app.engine.validators import ReviewValidationError
from app.github.authentication import GitHubAppAuth
from app.github.pull_requests import ChangedFile, GitHubPRClient
from app.github.reviews import GitHubReviewPublisher
from app.models.entities import (
    AIProvider,
    Finding,
    Installation,
    PullRequest,
    Repository,
    ReviewSession,
)
from app.providers.base import ProviderError
from app.providers.registry import create_provider
from app.security.encryption import CredentialEncryptor

logger = logging.getLogger(__name__)


class ReviewService:
    """Executes an end-to-end (full or incremental) Pull Request review."""

    def __init__(
        self,
        db: Session,
        settings: Settings,
        *,
        github_http_client: httpx.Client | None = None,
        provider_http_client: httpx.Client | None = None,
    ) -> None:
        self._db = db
        self._settings = settings
        self._auth = GitHubAppAuth(settings, http_client=github_http_client)
        self._pr_client = GitHubPRClient(settings, self._auth, http_client=github_http_client)
        self._publisher = GitHubReviewPublisher(settings, self._auth, http_client=github_http_client)
        self._provider_http_client = provider_http_client

    def _resolve_provider(self, repo: Repository, installation: Installation) -> AIProvider | None:
        if repo.provider_id:
            prov = self._db.get(AIProvider, repo.provider_id)
            if prov and prov.is_active:
                return prov
        if installation.default_provider_id:
            prov = self._db.get(AIProvider, installation.default_provider_id)
            if prov and prov.is_active:
                return prov
        return None

    def _load_existing_open_fingerprints(self, pr_id: int) -> dict[str, set[str]]:
        open_findings = (
            self._db.query(Finding)
            .filter(Finding.pull_request_id == pr_id, Finding.status == "open")
            .all()
        )
        by_file: dict[str, set[str]] = defaultdict(set)
        for f in open_findings:
            by_file[f.file_path].add(f.fingerprint)
        return by_file

    def execute_pr_review(
        self,
        *,
        repository_id: int,
        pull_request_id: int,
        installation_id: int,
        repo_full_name: str,
        pr_number: int,
        head_sha: str,
        before_sha: str | None = None,
        is_incremental: bool = False,
    ) -> ReviewSession | None:
        start = time.monotonic()

        repo = self._db.get(Repository, repository_id)
        pr = self._db.get(PullRequest, pull_request_id)
        if not repo or not pr or not repo.is_active:
            logger.info("Skipping review: repository or PR not active.")
            return None

        installation = self._db.get(Installation, repo.installation_id)
        if not installation or installation.status != "active":
            logger.info("Skipping review: installation %s is not active.", repo.installation_id)
            return None

        # Commit-level idempotency check: skip if this commit was already reviewed successfully
        existing_done = (
            self._db.query(ReviewSession)
            .filter(
                ReviewSession.pull_request_id == pr.id,
                ReviewSession.commit_sha == head_sha,
                ReviewSession.review_status == "completed",
            )
            .first()
        )
        if existing_done:
            logger.info("Commit %s on PR #%s already reviewed; skipping.", head_sha, pr_number)
            return existing_done

        provider_entity = self._resolve_provider(repo, installation)
        if not provider_entity:
            pr.review_status = "skipped_no_provider"
            self._db.commit()
            logger.warning("No active AI provider configured for %s.", repo_full_name)
            return None

        # 1. Fetch and validate .reviewbot.yml
        raw_yaml = self._pr_client.get_file_content(
            installation_id=installation_id,
            repo_full_name=repo_full_name,
            file_path=".reviewbot.yml",
            ref=head_sha,
        )
        try:
            config = parse_reviewbot_yaml(
                raw_yaml,
                max_files_hard_cap=self._settings.max_files_per_review_hard_cap,
            )
        except ConfigValidationError as exc:
            session = ReviewSession(
                pull_request_id=pr.id,
                commit_sha=head_sha,
                base_sha=before_sha,
                is_incremental=is_incremental,
                provider_type=provider_entity.provider_type,
                model_used=provider_entity.default_model,
                review_status="failed_config",
                error_message=str(exc),
                execution_duration_ms=int((time.monotonic() - start) * 1000),
                completed_at=datetime.now(timezone.utc),
            )
            pr.review_status = "failed_config"
            self._db.add(session)
            self._db.commit()
            return session

        if not config.review.enabled or not config.review.auto_review:
            pr.review_status = "skipped_disabled"
            self._db.commit()
            return None

        effective_incremental = bool(
            is_incremental and before_sha and config.review.behaviour.incremental_reviews
        )
        model_to_use = config.review.model or provider_entity.default_model

        session = ReviewSession(
            pull_request_id=pr.id,
            commit_sha=head_sha,
            base_sha=before_sha,
            is_incremental=effective_incremental,
            provider_type=provider_entity.provider_type,
            model_used=model_to_use,
            review_status="running",
        )
        self._db.add(session)
        pr.review_status = "running"
        self._db.commit()
        self._db.refresh(session)

        try:
            # 2. Fetch changed files (incremental compare if enabled, else full PR files)
            changed_files: list[ChangedFile]
            if effective_incremental and before_sha:
                changed_files = self._pr_client.get_compare_files(
                    installation_id=installation_id,
                    repo_full_name=repo_full_name,
                    base_sha=before_sha,
                    head_sha=head_sha,
                )
            else:
                changed_files = self._pr_client.get_pull_request_files(
                    installation_id=installation_id,
                    repo_full_name=repo_full_name,
                    pr_number=pr_number,
                    max_files=config.review.limits.maximum_files_per_review,
                )

            # 3. Fetch surrounding file contents at head_sha for bounded context
            file_contents: dict[str, str | None] = {}
            for cf in changed_files[: config.review.limits.maximum_files_per_review]:
                if cf.status != "removed" and cf.patch:
                    file_contents[cf.filename] = self._pr_client.get_file_content(
                        installation_id=installation_id,
                        repo_full_name=repo_full_name,
                        file_path=cf.filename,
                        ref=head_sha,
                    )

            # 4. Decrypt BYOK key & instantiate provider
            encryptor = CredentialEncryptor(self._settings.encryption_key)
            api_key = encryptor.decrypt(provider_entity.encrypted_api_key)
            ai_provider = create_provider(
                provider_type=provider_entity.provider_type,
                api_key=api_key,
                base_url=provider_entity.base_url,
                timeout_seconds=float(self._settings.review_timeout_seconds),
                http_client=self._provider_http_client,
            )

            existing_fps = self._load_existing_open_fingerprints(pr.id)

            orchestrator = ReviewOrchestrator(
                provider=ai_provider,
                max_diff_bytes_per_file=self._settings.max_diff_bytes_per_file,
            )
            result = orchestrator.run_review(
                repo_full_name=repo_full_name,
                pr_title=pr.title,
                model=model_to_use,
                changed_files=changed_files,
                file_contents=file_contents,
                config=config,
                existing_open_fingerprints_by_file=existing_fps,
                is_incremental=effective_incremental,
            )

            # 5. Mark resolved findings in DB
            if result.resolved_fingerprints:
                (
                    self._db.query(Finding)
                    .filter(
                        Finding.pull_request_id == pr.id,
                        Finding.status == "open",
                        Finding.fingerprint.in_(result.resolved_fingerprints),
                    )
                    .update({Finding.status: "resolved"}, synchronize_session=False)
                )

            # 6. Publish review to GitHub (if summary or inline comments enabled)
            if config.review.behaviour.summary or result.inline_comments:
                self._publisher.publish_review(
                    installation_id=installation_id,
                    repo_full_name=repo_full_name,
                    pr_number=pr_number,
                    commit_sha=head_sha,
                    summary_body=result.summary_markdown if config.review.behaviour.summary else "",
                    inline_comments=result.inline_comments if config.review.behaviour.inline_comments else [],
                )

            # 7. Persist new findings & complete session
            for finding_obj, fp, posted_inline in result.findings:
                self._db.add(
                    Finding(
                        review_session_id=session.id,
                        pull_request_id=pr.id,
                        fingerprint=fp,
                        category=finding_obj.category,
                        severity=finding_obj.severity,
                        title=finding_obj.title,
                        description=finding_obj.description,
                        suggestion=finding_obj.suggestion,
                        file_path=finding_obj.file,
                        line_number=finding_obj.line,
                        confidence=finding_obj.confidence,
                        status="open",
                        posted_inline=posted_inline,
                    )
                )

            session.review_status = "completed"
            session.summary_text = result.summary_markdown
            session.model_used = result.model_used
            session.prompt_tokens = result.usage.prompt_tokens
            session.completion_tokens = result.usage.completion_tokens
            session.total_tokens = result.usage.total_tokens
            session.execution_duration_ms = int((time.monotonic() - start) * 1000)
            session.completed_at = datetime.now(timezone.utc)

            pr.last_reviewed_sha = head_sha
            pr.review_status = "completed"
            pr.last_review_at = datetime.now(timezone.utc)
            self._db.commit()
            self._db.refresh(session)
            return session

        except (ProviderError, ReviewValidationError, Exception) as exc:
            logger.exception("Review session %s failed: %s", session.id, type(exc).__name__)
            session.review_status = "failed"
            session.error_message = str(exc)[:1000]
            session.execution_duration_ms = int((time.monotonic() - start) * 1000)
            session.completed_at = datetime.now(timezone.utc)
            pr.review_status = "failed"
            self._db.commit()
            return session
