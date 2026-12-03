import hashlib
import re
from dataclasses import dataclass

from app.engine.validators import NormalizedFinding

_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^a-z0-9 ]+")


def _normalize_text(text: str) -> str:
    lowered = text.lower().strip()
    cleaned = _PUNCT_RE.sub(" ", lowered)
    return _WS_RE.sub(" ", cleaned).strip()


def compute_finding_fingerprint(
    *,
    repo_full_name: str,
    file_path: str,
    category: str,
    title: str,
    code_context: str = "",
) -> str:
    """
    Compute a stable, line-number-independent SHA-256 fingerprint so shifting
    lines across commits does not cause duplicate comments.
    """
    parts = [
        repo_full_name.lower().strip(),
        file_path.strip().lstrip("./"),
        category.lower().strip(),
        _normalize_text(title),
        _normalize_text(code_context[:200]),
    ]
    raw = "|".join(parts).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class DeduplicationResult:
    new_findings: list[tuple[NormalizedFinding, str]]
    suppressed_fingerprints: list[str]
    resolved_fingerprints: list[str]


def deduplicate_findings(
    *,
    repo_full_name: str,
    findings: list[NormalizedFinding],
    code_lines_by_file: dict[str, dict[int, str]],
    existing_open_fingerprints_by_file: dict[str, set[str]],
    evaluated_files: set[str],
) -> DeduplicationResult:
    """
    Compare newly generated findings against previously open findings on this PR:
    - Suppress findings whose fingerprint already exists (either earlier in this PR or duplicate in same batch).
    - Mark previously open findings in re-evaluated files whose fingerprint no longer appears as resolved.
    """
    all_existing_open: set[str] = set()
    for fps in existing_open_fingerprints_by_file.values():
        all_existing_open.update(fps)

    seen_in_batch: set[str] = set()
    new_findings: list[tuple[NormalizedFinding, str]] = []
    suppressed: list[str] = []

    for finding in findings:
        line_text = code_lines_by_file.get(finding.file, {}).get(finding.line, "")
        fp = compute_finding_fingerprint(
            repo_full_name=repo_full_name,
            file_path=finding.file,
            category=finding.category,
            title=finding.title,
            code_context=line_text,
        )
        if fp in all_existing_open or fp in seen_in_batch:
            suppressed.append(fp)
            seen_in_batch.add(fp)
            continue
        seen_in_batch.add(fp)
        new_findings.append((finding, fp))

    resolved: list[str] = []
    for fpath in evaluated_files:
        for old_fp in existing_open_fingerprints_by_file.get(fpath, set()):
            if old_fp not in seen_in_batch:
                resolved.append(old_fp)

    return DeduplicationResult(
        new_findings=new_findings,
        suppressed_fingerprints=suppressed,
        resolved_fingerprints=resolved,
    )
