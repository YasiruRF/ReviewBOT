from collections import Counter
from typing import Any

from app.engine.validators import NormalizedFinding


def format_inline_comment(finding: NormalizedFinding) -> str:
    """Format an actionable, concise inline PR review comment per Section 4A."""
    severity_badge = finding.severity.upper()
    category_label = finding.category.capitalize()
    parts = [
        f"**[{severity_badge}] {finding.title}** (`{category_label}`)",
        "",
        finding.description,
    ]
    if finding.why_it_matters:
        parts.extend(["", f"**Why it matters:** {finding.why_it_matters}"])
    if finding.suggestion:
        parts.extend(["", f"**Suggested improvement:** {finding.suggestion}"])
    return "\n".join(parts)


def format_pr_summary(
    *,
    assessment: str,
    findings: list[NormalizedFinding],
    categories_reviewed: list[str],
    unmappable_findings: list[NormalizedFinding] | None = None,
    suppressed_count: int = 0,
    resolved_count: int = 0,
    is_incremental: bool = False,
) -> str:
    """Format a concise overall PR review summary per Section 4B."""
    counts = Counter(f.severity for f in findings)
    status_line = "Findings detected." if findings else "No issues detected."
    mode_suffix = " (Incremental)" if is_incremental else ""

    lines = [
        f"### ReviewBot — Code Review{mode_suffix}",
        "",
        f"**Status:** {status_line}",
        "",
        f"- **Critical:** {counts.get('critical', 0)}",
        f"- **High:** {counts.get('high', 0)}",
        f"- **Medium:** {counts.get('medium', 0)}",
        f"- **Low:** {counts.get('low', 0)}",
    ]
    if counts.get("informational", 0):
        lines.append(f"- **Informational:** {counts['informational']}")

    lines.extend(["", f"**Assessment:** {assessment}"])

    if findings:
        lines.extend(["", "**Main concerns:**"])
        for f in findings[:5]:
            lines.append(f"- `[{f.severity.upper()}]` {f.title} (`{f.file}:{f.line}`)")

    if unmappable_findings:
        lines.extend(["", "**Additional findings (outside diff hunks):**"])
        for f in unmappable_findings:
            lines.append(
                f"- `[{f.severity.upper()}]` **{f.title}** (`{f.file}:{f.line}`): {f.description}"
            )

    meta_notes: list[str] = []
    if suppressed_count:
        meta_notes.append(f"{suppressed_count} duplicate finding(s) suppressed")
    if resolved_count:
        meta_notes.append(f"{resolved_count} prior finding(s) resolved")
    if meta_notes:
        lines.extend(["", f"*Incremental tracking: {'; '.join(meta_notes)}.*"])

    cats = ", ".join(categories_reviewed) if categories_reviewed else "none"
    lines.extend(["", f"*Categories reviewed: {cats}*"])
    return "\n".join(lines)


def partition_inline_and_summary_findings(
    findings_with_fps: list[tuple[NormalizedFinding, str]],
    valid_lines_by_file: dict[str, dict[int, str]],
    allow_inline: bool = True,
) -> tuple[list[dict[str, Any]], list[tuple[NormalizedFinding, str, bool]]]:
    """
    Map findings to valid GitHub right-side diff lines.
    Returns (github_inline_comments, [(finding, fingerprint, posted_inline), ...]).
    """
    inline_comments: list[dict[str, Any]] = []
    annotated: list[tuple[NormalizedFinding, str, bool]] = []

    for finding, fp in findings_with_fps:
        valid_lines = valid_lines_by_file.get(finding.file, {})
        can_post_inline = allow_inline and (finding.line in valid_lines)
        if can_post_inline:
            inline_comments.append(
                {
                    "path": finding.file,
                    "line": finding.line,
                    "side": "RIGHT",
                    "body": format_inline_comment(finding),
                }
            )
        annotated.append((finding, fp, can_post_inline))

    return inline_comments, annotated
