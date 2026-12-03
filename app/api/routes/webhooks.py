import json
import logging
from typing import Any, Callable

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.db.session import get_db
from app.github.webhooks import (
    SUPPORTED_EVENTS,
    extract_review_trigger,
    handle_installation_event,
    handle_installation_repositories_event,
    is_bot_sender,
    record_delivery_if_new,
    verify_webhook_signature,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])

# Pluggable dispatcher (wired to Celery in Phase 4, injectable in tests)
_review_dispatcher: Callable[[dict[str, Any]], Any] | None = None


def set_review_dispatcher(dispatcher: Callable[[dict[str, Any]], Any] | None) -> None:
    global _review_dispatcher
    _review_dispatcher = dispatcher


def _dispatch_review(job: dict[str, Any], settings: Settings) -> str:
    if _review_dispatcher is not None:
        _review_dispatcher(job)
        return "dispatched"
    if settings.eager_reviews:
        from app.workers.tasks import run_pr_review_job

        run_pr_review_job(job)
        return "completed_eager"
    try:
        from app.workers.tasks import review_pull_request_task

        review_pull_request_task.delay(job)
        return "queued"
    except Exception:
        logger.warning("Celery broker unavailable; review job was not enqueued.")
        return "queued_deferred"


@router.post("/github", status_code=status.HTTP_202_ACCEPTED)
async def github_webhook(
    request: Request,
    x_github_event: str | None = Header(default=None),
    x_github_delivery: str | None = Header(default=None),
    x_hub_signature_256: str | None = Header(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    raw_body = await request.body()
    if len(raw_body) > settings.max_webhook_payload_bytes:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Payload too large.")

    if not verify_webhook_signature(raw_body, x_hub_signature_256, settings.github_webhook_secret):
        logger.warning("Rejected GitHub webhook with invalid signature (delivery=%s).", x_github_delivery)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook signature.")

    event_name = (x_github_event or "").strip()
    if event_name not in SUPPORTED_EVENTS:
        return {"status": "ignored", "event": event_name}

    if not record_delivery_if_new(db, x_github_delivery, event_name):
        return {"status": "duplicate", "delivery_id": x_github_delivery}

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed JSON payload.") from exc

    if event_name == "ping":
        return {"status": "ok", "event": "ping"}

    if event_name == "installation":
        return handle_installation_event(db, payload)

    if event_name == "installation_repositories":
        return handle_installation_repositories_event(db, payload)

    if event_name in {"pull_request_review", "pull_request_review_comment"}:
        if is_bot_sender(payload):
            return {"status": "ignored", "reason": "bot_event"}
        return {"status": "acknowledged", "event": event_name}

    if event_name == "push":
        return {"status": "acknowledged", "event": "push"}

    if event_name == "pull_request":
        job = extract_review_trigger(db, event_name, payload)
        if not job:
            return {"status": "ignored", "event": "pull_request", "action": payload.get("action")}
        dispatch_state = _dispatch_review(job, settings)
        return {
            "status": dispatch_state,
            "event": "pull_request",
            "pr_number": job["pr_number"],
            "commit_sha": job["head_sha"],
            "is_incremental": job["is_incremental"],
        }

    return {"status": "ignored", "event": event_name}
