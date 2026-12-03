import logging
from typing import Any

from app.config.settings import Settings, get_settings
from app.db.session import get_session_factory
from app.github.pull_requests import GitHubAPIError
from app.providers.base import ProviderRateLimitError, ProviderTimeoutError
from app.services.review_service import ReviewService
from app.workers.celery_app import celery_app
from app.workers.locks import DistributedLockManager

logger = logging.getLogger(__name__)


def run_pr_review_job(job: dict[str, Any], settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    lock_key = f"repo:{job['repository_id']}:pr:{job['pr_number']}"
    lock_manager = DistributedLockManager(
        redis_url=cfg.redis_url if cfg.app_env != "test" else None,
        ttl_seconds=cfg.review_timeout_seconds + 30,
    )

    with lock_manager.acquire(lock_key) as acquired:
        if not acquired:
            logger.info("Review already in progress for %s; skipping duplicate execution.", lock_key)
            return {"status": "locked_skip", "lock_key": lock_key}

        session_factory = get_session_factory(cfg.database_url)
        db = session_factory()
        try:
            service = ReviewService(db=db, settings=cfg)
            session = service.execute_pr_review(
                repository_id=job["repository_id"],
                pull_request_id=job["pull_request_id"],
                installation_id=job["installation_id"],
                repo_full_name=job["repo_full_name"],
                pr_number=job["pr_number"],
                head_sha=job["head_sha"],
                before_sha=job.get("before_sha"),
                is_incremental=bool(job.get("is_incremental", False)),
            )
            if not session:
                return {"status": "skipped"}
            return {
                "status": session.review_status,
                "session_id": session.id,
                "commit_sha": session.commit_sha,
            }
        finally:
            db.close()


@celery_app.task(
    name="reviewbot.review_pull_request",
    bind=True,
    autoretry_for=(ProviderRateLimitError, ProviderTimeoutError, GitHubAPIError),
    retry_backoff=True,
    retry_backoff_max=60,
    retry_jitter=True,
    max_retries=3,
)
def review_pull_request_task(self, job: dict[str, Any]) -> dict[str, Any]:
    logger.info(
        "Worker executing review task=%s repo=%s pr=#%s sha=%s",
        self.request.id,
        job.get("repo_full_name"),
        job.get("pr_number"),
        job.get("head_sha"),
    )
    return run_pr_review_job(job)
