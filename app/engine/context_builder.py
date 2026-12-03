from dataclasses import dataclass

from app.engine.config import ReviewBotConfig
from app.engine.prompts.builder import FileReviewContext
from app.github.diffs import detect_language, parse_patch_right_lines, should_skip_file
from app.github.pull_requests import ChangedFile


@dataclass(frozen=True)
class PreparedFile:
    context: FileReviewContext
    valid_right_lines: dict[int, str]


def extract_surrounding_window(
    full_source: str | None,
    valid_lines: dict[int, str],
    radius: int = 15,
    max_chars: int = 6000,
) -> str:
    """Extract numbered surrounding lines around changed diff hunks without sending entire large files."""
    if not full_source or not valid_lines:
        return ""
    lines = full_source.splitlines()
    total = len(lines)
    if total == 0:
        return ""

    min_line = max(1, min(valid_lines.keys()) - radius)
    max_line = min(total, max(valid_lines.keys()) + radius)

    chunks: list[str] = []
    char_count = 0
    for lineno in range(min_line, max_line + 1):
        entry = f"{lineno:>5}: {lines[lineno - 1]}"
        if char_count + len(entry) + 1 > max_chars:
            chunks.append("... [context truncated for token budget]")
            break
        chunks.append(entry)
        char_count += len(entry) + 1
    return "\n".join(chunks)


def build_file_contexts(
    changed_files: list[ChangedFile],
    file_contents: dict[str, str | None],
    config: ReviewBotConfig,
    max_diff_bytes_per_file: int = 100_000,
) -> list[PreparedFile]:
    """Filter changed files by config/limits and construct bounded review contexts."""
    allowed_langs = {lang.lower() for lang in config.review.languages}
    max_files = config.review.limits.maximum_files_per_review
    prepared: list[PreparedFile] = []

    for cf in changed_files:
        if len(prepared) >= max_files:
            break
        if cf.status == "removed" or not cf.patch:
            continue
        if should_skip_file(cf.filename):
            continue

        language = detect_language(cf.filename)
        if allowed_langs and language != "unknown" and language not in allowed_langs:
            continue

        patch_text = cf.patch
        if len(patch_text.encode("utf-8")) > max_diff_bytes_per_file:
            patch_text = patch_text[:max_diff_bytes_per_file] + "\n... [diff truncated]"

        valid_lines = parse_patch_right_lines(patch_text)
        if not valid_lines:
            continue

        surrounding = extract_surrounding_window(file_contents.get(cf.filename), valid_lines)
        ctx = FileReviewContext(
            path=cf.filename,
            language=language,
            patch=patch_text,
            surrounding_code=surrounding,
            valid_lines=tuple(sorted(valid_lines.keys())),
        )
        prepared.append(PreparedFile(context=ctx, valid_right_lines=valid_lines))

    return prepared
