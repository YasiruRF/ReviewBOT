from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ProviderCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    provider_type: str = Field(default="nvidia", min_length=1, max_length=64)
    api_key: str = Field(min_length=4, max_length=512)
    default_model: str = Field(min_length=1, max_length=255)
    base_url: str | None = Field(default=None, max_length=512)
    configuration: dict[str, Any] = Field(default_factory=dict)


class ProviderUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    api_key: str | None = Field(default=None, min_length=4, max_length=512)
    default_model: str | None = Field(default=None, min_length=1, max_length=255)
    base_url: str | None = Field(default=None, max_length=512)
    configuration: dict[str, Any] | None = None
    is_active: bool | None = None


class ProviderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    provider_type: str
    default_model: str
    base_url: str | None
    key_hint: str
    configuration: dict[str, Any]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class RepositoryUpdateRequest(BaseModel):
    is_active: bool | None = None
    provider_id: int | None = None
    configuration: dict[str, Any] | None = None


class RepositoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    github_repo_id: int
    installation_id: int
    full_name: str
    default_branch: str
    is_active: bool
    provider_id: int | None
    configuration: dict[str, Any]
    created_at: datetime


class InstallationBindProviderRequest(BaseModel):
    default_provider_id: int | None = None


class InstallationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    github_installation_id: int
    account_login: str
    account_type: str
    status: str
    default_provider_id: int | None
    created_at: datetime


class FindingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    review_session_id: int
    fingerprint: str
    category: str
    severity: str
    title: str
    description: str
    suggestion: str
    file_path: str
    line_number: int
    confidence: float
    status: str
    posted_inline: bool
    created_at: datetime


class ReviewSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    pull_request_id: int
    commit_sha: str
    base_sha: str | None
    is_incremental: bool
    provider_type: str
    model_used: str
    review_status: str
    summary_text: str | None
    error_message: str | None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    execution_duration_ms: int
    created_at: datetime
    completed_at: datetime | None


class ReviewSessionDetailResponse(ReviewSessionResponse):
    findings: list[FindingResponse] = Field(default_factory=list)
    repo_full_name: str = ""
    pr_number: int = 0
    pr_title: str = ""


class OverviewStatsResponse(BaseModel):
    installed_repositories: int
    active_providers: int
    total_reviews: int
    total_findings: int
    total_tokens_used: int
    severity_distribution: dict[str, int]
    recent_reviews: list[ReviewSessionDetailResponse]
