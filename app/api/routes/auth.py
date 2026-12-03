from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.db.session import get_db
from app.models.entities import User
from app.security.auth import create_access_token, get_current_user

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class GitHubOAuthCallbackRequest(BaseModel):
    code: str


@router.get("/github/login")
def github_login_url(settings: Settings = Depends(get_settings)) -> dict[str, str]:
    if not settings.github_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub OAuth is not configured on this server.",
        )
    params = urlencode({"client_id": settings.github_client_id, "scope": "read:user user:email"})
    return {"authorize_url": f"https://github.com/login/oauth/authorize?{params}"}


@router.post("/github/callback")
def github_oauth_callback(
    payload: GitHubOAuthCallbackRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    if not settings.github_client_id or not settings.github_client_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub OAuth credentials are not configured.",
        )

    with httpx.Client(timeout=15.0) as client:
        token_resp = client.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            json={
                "client_id": settings.github_client_id,
                "client_secret": settings.github_client_secret,
                "code": payload.code,
            },
        )
        if token_resp.status_code >= 400:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="OAuth token exchange failed.")
        access_token = token_resp.json().get("access_token")
        if not access_token:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing GitHub access token.")

        user_resp = client.get(
            f"{settings.github_api_base_url.rstrip('/')}/user",
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/vnd.github+json"},
        )
        if user_resp.status_code >= 400:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Failed to fetch GitHub profile.")
        profile = user_resp.json()

    gh_id = int(profile["id"])
    login = str(profile["login"])
    user = db.query(User).filter(User.github_account_id == gh_id).first()
    if not user:
        user = User(
            github_account_id=gh_id,
            github_login=login,
            email=profile.get("email"),
            avatar_url=profile.get("avatar_url"),
            account_metadata={"name": profile.get("name")},
        )
        db.add(user)
    else:
        user.github_login = login
        user.email = profile.get("email") or user.email
        user.avatar_url = profile.get("avatar_url") or user.avatar_url
    db.commit()
    db.refresh(user)

    jwt_token = create_access_token(user.id, user.github_login, settings)
    return {
        "access_token": jwt_token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "github_account_id": user.github_account_id,
            "github_login": user.github_login,
            "email": user.email,
            "avatar_url": user.avatar_url,
        },
    }


@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    return {
        "id": current_user.id,
        "github_account_id": current_user.github_account_id,
        "github_login": current_user.github_login,
        "email": current_user.email,
        "avatar_url": current_user.avatar_url,
        "created_at": current_user.created_at,
    }
