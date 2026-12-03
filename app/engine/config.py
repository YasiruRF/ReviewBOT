from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

MAX_CONFIG_YAML_BYTES = 64 * 1024

SeverityLiteral = Literal["critical", "high", "medium", "low", "informational"]

SEVERITY_RANK: dict[str, int] = {
    "informational": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


class ConfigValidationError(ValueError):
    """Raised when .reviewbot.yml is malformed or contains invalid values."""


class CategoriesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    logic: bool = True
    security: bool = True
    performance: bool = True
    architecture: bool = True
    standards: bool = True
    documentation: bool = False

    def enabled_categories(self) -> list[str]:
        return [name for name, enabled in self.model_dump().items() if enabled]


class BehaviourConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inline_comments: bool = True
    summary: bool = True
    incremental_reviews: bool = True
    approve_pull_requests: bool = False  # Always ignored / never auto-approves per spec


class LimitsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    maximum_findings: int = Field(default=20, ge=1, le=100)
    maximum_files_per_review: int = Field(default=50, ge=1, le=100)


class ReviewSectionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    auto_review: bool = True
    model: str | None = None
    minimum_severity: SeverityLiteral = "low"
    categories: CategoriesConfig = Field(default_factory=CategoriesConfig)
    behaviour: BehaviourConfig = Field(default_factory=BehaviourConfig)
    languages: list[str] = Field(
        default_factory=lambda: ["python", "java", "cpp", "javascript", "typescript", "go", "rust"]
    )
    limits: LimitsConfig = Field(default_factory=LimitsConfig)


class ReviewBotConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    review: ReviewSectionConfig = Field(default_factory=ReviewSectionConfig)

    def clamp_to_hard_caps(self, max_files_hard_cap: int) -> "ReviewBotConfig":
        if self.review.limits.maximum_files_per_review > max_files_hard_cap:
            self.review.limits.maximum_files_per_review = max_files_hard_cap
        # Enforce non-invasive invariant: never auto-approve PRs
        self.review.behaviour.approve_pull_requests = False
        return self


def parse_reviewbot_yaml(
    raw_yaml: str | bytes | None,
    *,
    max_files_hard_cap: int = 100,
) -> ReviewBotConfig:
    """Safely parse and validate .reviewbot.yml, returning defaults if missing."""
    if raw_yaml is None:
        return ReviewBotConfig().clamp_to_hard_caps(max_files_hard_cap)

    raw_bytes = raw_yaml.encode("utf-8") if isinstance(raw_yaml, str) else raw_yaml
    if len(raw_bytes) > MAX_CONFIG_YAML_BYTES:
        raise ConfigValidationError(".reviewbot.yml exceeds maximum allowed size of 64 KB.")

    text = raw_bytes.decode("utf-8").strip()
    if not text:
        return ReviewBotConfig().clamp_to_hard_caps(max_files_hard_cap)

    try:
        parsed = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigValidationError(f"Invalid YAML syntax in .reviewbot.yml: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ConfigValidationError(".reviewbot.yml root must be a YAML mapping.")

    try:
        cfg = ReviewBotConfig.model_validate(parsed)
    except ValidationError as exc:
        raise ConfigValidationError(f"Invalid .reviewbot.yml configuration: {exc}") from exc

    return cfg.clamp_to_hard_caps(max_files_hard_cap)
