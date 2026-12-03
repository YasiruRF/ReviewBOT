from dataclasses import dataclass
from typing import Any

from app.engine.config import ReviewBotConfig
from app.engine.context_builder import PreparedFile, build_file_contexts
from app.engine.deduplication import deduplicate_findings
from app.engine.prompts.builder import build_review_prompt
from app.engine.reporter import format_pr_summary, partition_inline_and_summary_findings
from app.engine.validators import NormalizedFinding, validate_and_normalize_response
from app.github.pull_requests import ChangedFile
from app.providers.base import BaseAIProvider, ProviderRequest, TokenUsage


@dataclass(frozen=True)
class OrchestratedReview:
    summary_markdown: str
    assessment: str
    inline_comments: list[dict[str, Any]]
    findings: list[tuple[NormalizedFinding, str, bool]]  # (finding, fingerprint, posted_inline)
    suppressed_fingerprints: list[str]
    resolved_fingerprints: list[str]
    usage: TokenUsage
    model_used: str
    files_reviewed: int


class ReviewOrchestrator:
    """
    Central provider-independent and GitHub-independent review engine.
    Coordinates context building, prompt construction, LLM inference,
    validation, deduplication, diff-line mapping, and report formatting.
    """

    def __init__(self, provider: BaseAIProvider, max_diff_bytes_per_file: int = 100_000) -> None:
        self._provider = provider
        self._max_diff_bytes_per_file = max_diff_bytes_per_file

    def run_review(
        self,
        *,
        repo_full_name: str,
        pr_title: str,
        model: str,
        changed_files: list[ChangedFile],
        file_contents: dict[str, str | None],
        config: ReviewBotConfig,
        existing_open_fingerprints_by_file: dict[str, set[str]] | None = None,
        is_incremental: bool = False,
    ) -> OrchestratedReview:
        enabled_categories = config.review.categories.enabled_categories()
        prepared: list[PreparedFile] = build_file_contexts(
            changed_files=changed_files,
            file_contents=file_contents,
            config=config,
            max_diff_bytes_per_file=self._max_diff_bytes_per_file,
        )

        if not prepared or not enabled_categories:
            summary_md = format_pr_summary(
                assessment="No reviewable code changes matched the repository configuration.",
                findings=[],
                categories_reviewed=enabled_categories,
                is_incremental=is_incremental,
            )
            return OrchestratedReview(
                summary_markdown=summary_md,
                assessment="No reviewable code changes matched the repository configuration.",
                inline_comments=[],
                findings=[],
                suppressed_fingerprints=[],
                resolved_fingerprints=[],
                usage=TokenUsage(),
                model_used=model,
                files_reviewed=0,
            )

        built_prompt = build_review_prompt(
            repo_full_name=repo_full_name,
            pr_title=pr_title,
            files=[p.context for p in prepared],
            enabled_categories=enabled_categories,
            minimum_severity=config.review.minimum_severity,
            maximum_findings=config.review.limits.maximum_findings,
        )

        provider_resp = self._provider.generate(
            ProviderRequest(
                model=model,
                system_prompt=built_prompt.system_prompt,
                user_prompt=built_prompt.user_prompt,
            )
        )

        valid_lines_by_file = {p.context.path: p.valid_right_lines for p in prepared}
        evaluated_files = set(valid_lines_by_file.keys())

        normalized = validate_and_normalize_response(
            provider_resp.content,
            allowed_files=evaluated_files,
            enabled_categories=set(enabled_categories),
            minimum_severity=config.review.minimum_severity,
            maximum_findings=config.review.limits.maximum_findings,
        )

        dedup = deduplicate_findings(
            repo_full_name=repo_full_name,
            findings=normalized.findings,
            code_lines_by_file=valid_lines_by_file,
            existing_open_fingerprints_by_file=existing_open_fingerprints_by_file or {},
            evaluated_files=evaluated_files,
        )

        inline_comments, annotated = partition_inline_and_summary_findings(
            findings_with_fps=dedup.new_findings,
            valid_lines_by_file=valid_lines_by_file,
            allow_inline=config.review.behaviour.inline_comments,
        )

        new_finding_objs = [item[0] for item in annotated]
        unmappable = [item[0] for item in annotated if not item[2] and config.review.behaviour.inline_comments]

        summary_md = format_pr_summary(
            assessment=normalized.summary,
            findings=new_finding_objs,
            categories_reviewed=enabled_categories,
            unmappable_findings=unmappable,
            suppressed_count=len(dedup.suppressed_fingerprints),
            resolved_count=len(dedup.resolved_fingerprints),
            is_incremental=is_incremental,
        )

        return OrchestratedReview(
            summary_markdown=summary_md,
            assessment=normalized.summary,
            inline_comments=inline_comments,
            findings=annotated,
            suppressed_fingerprints=dedup.suppressed_fingerprints,
            resolved_fingerprints=dedup.resolved_fingerprints,
            usage=provider_resp.usage,
            model_used=provider_resp.model,
            files_reviewed=len(prepared),
        )
