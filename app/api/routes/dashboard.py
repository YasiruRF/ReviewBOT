from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.entities import (
    AIProvider,
    Finding,
    Installation,
    PullRequest,
    Repository,
    ReviewSession,
    User,
)
from app.schemas.api import (
    FindingResponse,
    InstallationBindProviderRequest,
    InstallationResponse,
    OverviewStatsResponse,
    RepositoryResponse,
    RepositoryUpdateRequest,
    ReviewSessionDetailResponse,
)
from app.security.auth import get_current_user

router = APIRouter(prefix="/api/v1", tags=["dashboard"])


def _is_admin(user: User) -> bool:
    return user.github_account_id == 0 or user.account_metadata.get("role") == "admin"


def _accessible_installations_query(db: Session, user: User):
    q = db.query(Installation)
    if not _is_admin(user):
        q = q.filter(
            (Installation.owner_user_id == user.id)
            | (Installation.account_login == user.github_login)
        )
    return q


def _accessible_repo_ids(db: Session, user: User) -> list[int]:
    inst_ids = [row[0] for row in _accessible_installations_query(db, user).with_entities(Installation.id).all()]
    if not inst_ids:
        return []
    return [
        row[0]
        for row in db.query(Repository.id).filter(Repository.installation_id.in_(inst_ids)).all()
    ]


def _serialize_session_detail(db: Session, session: ReviewSession) -> ReviewSessionDetailResponse:
    pr = db.get(PullRequest, session.pull_request_id)
    repo = db.get(Repository, pr.repository_id) if pr else None
    findings = (
        db.query(Finding)
        .filter(Finding.review_session_id == session.id)
        .order_by(Finding.id.asc())
        .all()
    )
    return ReviewSessionDetailResponse(
        id=session.id,
        pull_request_id=session.pull_request_id,
        commit_sha=session.commit_sha,
        base_sha=session.base_sha,
        is_incremental=session.is_incremental,
        provider_type=session.provider_type,
        model_used=session.model_used,
        review_status=session.review_status,
        summary_text=session.summary_text,
        error_message=session.error_message,
        prompt_tokens=session.prompt_tokens,
        completion_tokens=session.completion_tokens,
        total_tokens=session.total_tokens,
        execution_duration_ms=session.execution_duration_ms,
        created_at=session.created_at,
        completed_at=session.completed_at,
        findings=[FindingResponse.model_validate(f) for f in findings],
        repo_full_name=repo.full_name if repo else "",
        pr_number=pr.pr_number if pr else 0,
        pr_title=pr.title if pr else "",
    )


@router.get("/dashboard/overview", response_model=OverviewStatsResponse)
def get_dashboard_overview(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OverviewStatsResponse:
    repo_ids = _accessible_repo_ids(db, current_user)
    active_providers = (
        db.query(AIProvider)
        .filter(AIProvider.user_id == current_user.id, AIProvider.is_active.is_(True))
        .count()
    )

    if not repo_ids:
        return OverviewStatsResponse(
            installed_repositories=0,
            active_providers=active_providers,
            total_reviews=0,
            total_findings=0,
            total_tokens_used=0,
            severity_distribution={"critical": 0, "high": 0, "medium": 0, "low": 0, "informational": 0},
            recent_reviews=[],
        )

    pr_ids = [row[0] for row in db.query(PullRequest.id).filter(PullRequest.repository_id.in_(repo_ids)).all()]
    sessions = (
        db.query(ReviewSession)
        .filter(ReviewSession.pull_request_id.in_(pr_ids))
        .order_by(ReviewSession.created_at.desc())
        .all()
        if pr_ids
        else []
    )
    findings = (
        db.query(Finding).filter(Finding.pull_request_id.in_(pr_ids)).all()
        if pr_ids
        else []
    )

    sev_counts = Counter(f.severity for f in findings)
    severity_dist = {
        level: sev_counts.get(level, 0)
        for level in ("critical", "high", "medium", "low", "informational")
    }

    return OverviewStatsResponse(
        installed_repositories=len(repo_ids),
        active_providers=active_providers,
        total_reviews=len(sessions),
        total_findings=len(findings),
        total_tokens_used=sum(s.total_tokens for s in sessions),
        severity_distribution=severity_dist,
        recent_reviews=[_serialize_session_detail(db, s) for s in sessions[:10]],
    )


@router.get("/installations", response_model=list[InstallationResponse])
def list_installations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Installation]:
    return _accessible_installations_query(db, current_user).order_by(Installation.created_at.desc()).all()


@router.patch("/installations/{installation_id}/provider", response_model=InstallationResponse)
def bind_installation_provider(
    installation_id: int,
    payload: InstallationBindProviderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Installation:
    inst = _accessible_installations_query(db, current_user).filter(Installation.id == installation_id).first()
    if not inst:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Installation not found.")

    if payload.default_provider_id is not None:
        prov = db.get(AIProvider, payload.default_provider_id)
        if not prov or prov.user_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found.")
        inst.default_provider_id = prov.id
    else:
        inst.default_provider_id = None

    db.commit()
    db.refresh(inst)
    return inst


@router.get("/repositories", response_model=list[RepositoryResponse])
def list_repositories(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Repository]:
    repo_ids = _accessible_repo_ids(db, current_user)
    if not repo_ids:
        return []
    return (
        db.query(Repository)
        .filter(Repository.id.in_(repo_ids))
        .order_by(Repository.full_name.asc())
        .all()
    )


@router.patch("/repositories/{repo_id}", response_model=RepositoryResponse)
def update_repository(
    repo_id: int,
    payload: RepositoryUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Repository:
    repo_ids = _accessible_repo_ids(db, current_user)
    if repo_id not in repo_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found.")

    repo = db.get(Repository, repo_id)
    assert repo is not None

    if payload.is_active is not None:
        repo.is_active = payload.is_active
    if payload.configuration is not None:
        repo.configuration = payload.configuration
    if payload.provider_id is not None:
        prov = db.get(AIProvider, payload.provider_id)
        if not prov or prov.user_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found.")
        repo.provider_id = prov.id

    db.commit()
    db.refresh(repo)
    return repo


@router.get("/reviews", response_model=list[ReviewSessionDetailResponse])
def list_reviews(
    limit: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ReviewSessionDetailResponse]:
    repo_ids = _accessible_repo_ids(db, current_user)
    if not repo_ids:
        return []
    pr_ids = [row[0] for row in db.query(PullRequest.id).filter(PullRequest.repository_id.in_(repo_ids)).all()]
    if not pr_ids:
        return []
    sessions = (
        db.query(ReviewSession)
        .filter(ReviewSession.pull_request_id.in_(pr_ids))
        .order_by(ReviewSession.created_at.desc())
        .limit(limit)
        .all()
    )
    return [_serialize_session_detail(db, s) for s in sessions]


@router.get("/reviews/{session_id}", response_model=ReviewSessionDetailResponse)
def get_review_detail(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReviewSessionDetailResponse:
    repo_ids = _accessible_repo_ids(db, current_user)
    session = db.get(ReviewSession, session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review session not found.")
    pr = db.get(PullRequest, session.pull_request_id)
    if not pr or pr.repository_id not in repo_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review session not found.")
    return _serialize_session_detail(db, session)
