import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.engine.config import SEVERITY_RANK

CategoryLiteral = Literal[
    "logic",
    "security",
    "performance",
    "architecture",
    "standards",
    "documentation",
]

SeverityLiteral = Literal["critical", "high", "medium", "low", "informational"]


class ReviewValidationError(ValueError):
    """Raised when an LLM review response fails schema validation."""


class NormalizedFinding(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default="", max_length=64)
    category: CategoryLiteral
    severity: SeverityLiteral
    title: str = Field(min_length=3, max_length=255)
    description: str = Field(min_length=5, max_length=4000)
    why_it_matters: str = Field(default="", max_length=2000)
    suggestion: str = Field(default="", max_length=4000)
    file: str = Field(min_length=1, max_length=512)
    line: int = Field(ge=1)
    confidence: float = Field(ge=0.0, le=1.0)

    @field_validator("category", "severity", mode="before")
    @classmethod
    def _normalize_enum_str(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower()
        return v

    @field_validator("file", mode="before")
    @classmethod
    def _clean_file_path(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lstrip("./")
        return v


class NormalizedReviewResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str = Field(min_length=1, max_length=4000)
    findings: list[NormalizedFinding] = Field(default_factory=list)


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)


def _extract_json_text(raw_content: str) -> str:
    text = raw_content.strip()
    if text.startswith("{") and text.endswith("}"):
        return text
    match = _JSON_FENCE_RE.search(text)
    if match:
        return match.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    raise ReviewValidationError("Model output did not contain a valid JSON object.")


def validate_and_normalize_response(
    raw_content: str,
    *,
    allowed_files: set[str] | None = None,
    enabled_categories: set[str] | None = None,
    minimum_severity: str = "informational",
    maximum_findings: int = 20,
    minimum_confidence: float = 0.5,
) -> NormalizedReviewResult:
    """
    Strictly parse, validate, and filter LLM output.
    Invalid JSON or schema violations raise ReviewValidationError and are never published.
    """
    json_text = _extract_json_text(raw_content)
    try:
        payload = json.loads(json_text)
    except json.JSONDecodeError as exc:
        raise ReviewValidationError(f"Malformed JSON in model output: {exc}") from exc

    if not isinstance(payload, dict):
        raise ReviewValidationError("Model output JSON root must be an object.")

    try:
        result = NormalizedReviewResult.model_validate(payload)
    except ValidationError as exc:
        raise ReviewValidationError(f"Model output failed schema validation: {exc}") from exc

    min_rank = SEVERITY_RANK.get(minimum_severity.lower(), 0)
    filtered: list[NormalizedFinding] = []
    for idx, finding in enumerate(result.findings, start=1):
        if allowed_files is not None and finding.file not in allowed_files:
            continue
        if enabled_categories is not None and finding.category not in enabled_categories:
            continue
        if SEVERITY_RANK[finding.severity] < min_rank:
            continue
        if finding.confidence < minimum_confidence:
            continue
        if not finding.id:
            finding.id = f"finding-{idx:03d}"
        filtered.append(finding)

    # Sort highest severity first, then highest confidence
    filtered.sort(key=lambda f: (SEVERITY_RANK[f.severity], f.confidence), reverse=True)
    return NormalizedReviewResult(
        summary=result.summary,
        findings=filtered[:maximum_findings],
    )
