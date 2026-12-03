from functools import lru_cache
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_env: str = "development"
    app_name: str = "ReviewBot"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:3000"

    # Database & Cache
    database_url: str = "sqlite:///./reviewbot_dev.db"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # Security
    encryption_key: str = ""
    jwt_secret_key: str = "dev-insecure-jwt-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440
    admin_api_key: str = ""

    # GitHub App
    github_app_id: str = ""
    github_private_key_pem: str = ""
    github_webhook_secret: str = ""
    github_client_id: str = ""
    github_client_secret: str = ""
    github_api_base_url: str = "https://api.github.com"

    # Safety Ceilings
    max_webhook_payload_bytes: int = Field(default=5 * 1024 * 1024, ge=1024)
    max_files_per_review_hard_cap: int = Field(default=100, ge=1, le=500)
    max_diff_bytes_per_file: int = Field(default=100_000, ge=1024)
    review_timeout_seconds: int = Field(default=120, ge=10, le=600)
    rate_limit_requests_per_minute: int = Field(default=120, ge=10)

    # Execution mode
    eager_reviews: bool = False

    @field_validator("github_private_key_pem", mode="before")
    @classmethod
    def _unescape_pem_newlines(cls, v: str) -> str:
        if isinstance(v, str) and "\\n" in v:
            return v.replace("\\n", "\n")
        return v

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
