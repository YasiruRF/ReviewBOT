from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.db.session import get_db
from app.models.entities import AIProvider, User
from app.providers.base import ProviderError
from app.providers.registry import create_provider, supported_providers
from app.schemas.api import ProviderCreateRequest, ProviderResponse, ProviderUpdateRequest
from app.security.auth import get_current_user
from app.security.encryption import CredentialEncryptor, EncryptionError, mask_api_key

router = APIRouter(prefix="/api/v1/providers", tags=["providers"])


def _get_encryptor(settings: Settings) -> CredentialEncryptor:
    try:
        return CredentialEncryptor(settings.encryption_key)
    except EncryptionError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server encryption key is not configured.",
        ) from exc


@router.get("/supported")
def list_supported_providers() -> dict[str, list[str]]:
    return {"providers": supported_providers()}


@router.get("", response_model=list[ProviderResponse])
def list_providers(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AIProvider]:
    return (
        db.query(AIProvider)
        .filter(AIProvider.user_id == current_user.id)
        .order_by(AIProvider.created_at.desc())
        .all()
    )


@router.post("", response_model=ProviderResponse, status_code=status.HTTP_201_CREATED)
def create_ai_provider(
    payload: ProviderCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AIProvider:
    ptype = payload.provider_type.lower().strip()
    if ptype not in supported_providers():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported provider_type '{payload.provider_type}'.",
        )

    encryptor = _get_encryptor(settings)
    encrypted = encryptor.encrypt(payload.api_key)

    provider = AIProvider(
        user_id=current_user.id,
        name=payload.name.strip(),
        provider_type=ptype,
        default_model=payload.default_model.strip(),
        base_url=payload.base_url.strip() if payload.base_url else None,
        configuration=payload.configuration,
        encrypted_api_key=encrypted,
        key_hint=mask_api_key(payload.api_key),
        is_active=True,
    )
    db.add(provider)
    db.commit()
    db.refresh(provider)
    return provider


@router.patch("/{provider_id}", response_model=ProviderResponse)
def update_ai_provider(
    provider_id: int,
    payload: ProviderUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AIProvider:
    provider = db.get(AIProvider, provider_id)
    if not provider or provider.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found.")

    if payload.name is not None:
        provider.name = payload.name.strip()
    if payload.default_model is not None:
        provider.default_model = payload.default_model.strip()
    if payload.base_url is not None:
        provider.base_url = payload.base_url.strip() or None
    if payload.configuration is not None:
        provider.configuration = payload.configuration
    if payload.is_active is not None:
        provider.is_active = payload.is_active
    if payload.api_key is not None:
        encryptor = _get_encryptor(settings)
        provider.encrypted_api_key = encryptor.encrypt(payload.api_key)
        provider.key_hint = mask_api_key(payload.api_key)

    db.commit()
    db.refresh(provider)
    return provider


@router.delete("/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_ai_provider(
    provider_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    provider = db.get(AIProvider, provider_id)
    if not provider or provider.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found.")
    db.delete(provider)
    db.commit()


@router.post("/{provider_id}/test")
def test_ai_provider_connection(
    provider_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    provider = db.get(AIProvider, provider_id)
    if not provider or provider.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found.")

    encryptor = _get_encryptor(settings)
    api_key = encryptor.decrypt(provider.encrypted_api_key)
    client = create_provider(
        provider_type=provider.provider_type,
        api_key=api_key,
        base_url=provider.base_url,
    )
    try:
        return client.test_connection(model=provider.default_model)
    except ProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
