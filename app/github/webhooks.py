import hashlib
import hmac
import logging
from typing import Any

from sqlalchemy.orm import Session

from app.models.entities import Installation, PullRequest, Repository, WebhookDelivery

logger = logging.getLogger(__name__)

SUPPORTED_EVENTS = {
    "installation",
    "installation_repositories",
    "pull_request",
    "pull_request_review",
    "pull_request_review_comment",
    "push",
    "ping",
}

REVIEWABLE_PR_ACTIONS = {"opened", "reopened", "synchronize", "ready_for_review"}


def verify_webhook_signature(raw_body: bytes, signature_header: str | None, secret: str) -> bool:
    """Verify GitHub X-Hub-Signature-256 header using constant-time comparison."""
    if not secret or not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def record_delivery_if_new(db: Session, delivery_id: str | None, event_name: str) -> bool:
    """Return True if this delivery_id has not been processed before, else False."""
    if not delivery_id:
        return True
    existing = db.get(WebhookDelivery, delivery_id)
    if existing is not None:
        return False
    db.add(WebhookDelivery(delivery_id=delivery_id, event_name=event_name))
    db.commit()
    return True


def handle_installation_event(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    action = payload.get("action", "")
    inst_data = payload.get("installation", {})
    github_inst_id = inst_data.get("id")
    if not github_inst_id:
        return {"status": "ignored", "reason": "missing installation id"}

    account = inst_data.get("account", {})
    login = account.get("login", "unknown")
    account_type = account.get("type", "User")

    inst = (
        db.query(Installation)
        .filter(Installation.github_installation_id == github_inst_id)
        .first()
    )
    if action == "created":
        if not inst:
            inst = Installation(
                github_installation_id=github_inst_id,
                account_login=login,
                account_type=account_type,
                status="active",
            )
            db.add(inst)
            db.flush()
        else:
            inst.status = "active"
            inst.account_login = login

        for repo_data in payload.get("repositories", []):
            _upsert_repository(db, inst.id, repo_data)
        db.commit()
        return {"status": "ok", "action": "installation_created", "installation_id": inst.id}

    if action == "deleted" and inst:
        inst.status = "removed"
        for repo in inst.repositories:
            repo.is_active = False
        db.commit()
        return {"status": "ok", "action": "installation_removed", "installation_id": inst.id}

    if action in {"suspend", "unsuspend"} and inst:
        inst.status = "suspended" if action == "suspend" else "active"
        db.commit()
        return {"status": "ok", "action": f"installation_{action}", "installation_id": inst.id}

    return {"status": "ignored", "action": action}


def handle_installation_repositories_event(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    inst_data = payload.get("installation", {})
    github_inst_id = inst_data.get("id")
    inst = (
        db.query(Installation)
        .filter(Installation.github_installation_id == github_inst_id)
        .first()
    )
    if not inst:
        account = inst_data.get("account", {})
        inst = Installation(
            github_installation_id=github_inst_id,
            account_login=account.get("login", "unknown"),
            account_type=account.get("type", "User"),
            status="active",
        )
        db.add(inst)
        db.flush()

    added = 0
    for repo_data in payload.get("repositories_added", []):
        _upsert_repository(db, inst.id, repo_data)
        added += 1

    removed = 0
    for repo_data in payload.get("repositories_removed", []):
        repo = (
            db.query(Repository)
            .filter(Repository.github_repo_id == repo_data.get("id"))
            .first()
        )
        if repo:
            repo.is_active = False
            removed += 1

    db.commit()
    return {"status": "ok", "added": added, "removed": removed}


def extract_review_trigger(db: Session, event_name: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    """
    Upsert PR state for reviewable pull_request events and return job arguments
    if a review should be triggered, else None.
    """
    if event_name != "pull_request":
        return None

    action = payload.get("action", "")
    if action not in REVIEWABLE_PR_ACTIONS:
        return None

    pr_data = payload.get("pull_request", {})
    if pr_data.get("draft", False) and action != "ready_for_review":
        return None

    repo_data = payload.get("repository", {})
    inst_data = payload.get("installation", {})
    github_inst_id = inst_data.get("id")
    github_repo_id = repo_data.get("id")
    full_name = repo_data.get("full_name")
    pr_number = pr_data.get("number")
    head_sha = pr_data.get("head", {}).get("sha")
    base_sha = payload.get("before") if action == "synchronize" else pr_data.get("base", {}).get("sha")

    if not all([github_inst_id, github_repo_id, full_name, pr_number, head_sha]):
        return None

    inst = (
        db.query(Installation)
        .filter(Installation.github_installation_id == github_inst_id)
        .first()
    )
    if not inst:
        owner = repo_data.get("owner", {})
        inst = Installation(
            github_installation_id=github_inst_id,
            account_login=owner.get("login", "unknown"),
            account_type=owner.get("type", "User"),
            status="active",
        )
        db.add(inst)
        db.flush()

    repo = _upsert_repository(db, inst.id, repo_data)
    pr = (
        db.query(PullRequest)
        .filter(PullRequest.repository_id == repo.id, PullRequest.pr_number == pr_number)
        .first()
    )
    if not pr:
        pr = PullRequest(
            repository_id=repo.id,
            pr_number=pr_number,
            title=pr_data.get("title", "")[:512],
            current_commit_sha=head_sha,
            review_status="queued",
        )
        db.add(pr)
    else:
        pr.title = pr_data.get("title", pr.title)[:512]
        pr.current_commit_sha = head_sha
        pr.review_status = "queued"

    db.commit()
    db.refresh(pr)

    return {
        "repository_id": repo.id,
        "pull_request_id": pr.id,
        "installation_id": github_inst_id,
        "repo_full_name": full_name,
        "pr_number": pr_number,
        "head_sha": head_sha,
        "before_sha": base_sha if action == "synchronize" else None,
        "is_incremental": action == "synchronize" and bool(pr.last_reviewed_sha),
    }


def is_bot_sender(payload: dict[str, Any]) -> bool:
    sender = payload.get("sender") or {}
    return sender.get("type") == "Bot"


def _upsert_repository(db: Session, installation_pk: int, repo_data: dict[str, Any]) -> Repository:
    github_repo_id = repo_data["id"]
    full_name = repo_data["full_name"]
    default_branch = repo_data.get("default_branch", "main")
    repo = db.query(Repository).filter(Repository.github_repo_id == github_repo_id).first()
    if not repo:
        repo = Repository(
            github_repo_id=github_repo_id,
            installation_id=installation_pk,
            full_name=full_name,
            default_branch=default_branch,
            is_active=True,
        )
        db.add(repo)
        db.flush()
    else:
        repo.installation_id = installation_pk
        repo.full_name = full_name
        repo.default_branch = default_branch
        repo.is_active = True
    return repo
