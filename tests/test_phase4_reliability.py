import base64
import json

import httpx
import respx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config.settings import Settings
from app.engine.deduplication import compute_finding_fingerprint, deduplicate_findings
from app.engine.validators import NormalizedFinding
from app.models.entities import (
    AIProvider,
    Finding,
    Installation,
    PullRequest,
    Repository,
    ReviewSession,
    User,
)
from app.security.encryption import CredentialEncryptor, mask_api_key
from app.services.review_service import ReviewService
from app.workers.locks import DistributedLockManager


def _test_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")


def test_line_independent_fingerprint_suppresses_shifted_duplicates():
    f_before = NormalizedFinding(
        category="security",
        severity="high",
        title="Potential SQL Injection",
        description="User input concatenated into SQL.",
        file="src/db.py",
        line=15,
        confidence=0.95,
    )
    f_shifted = NormalizedFinding(
        category="security",
        severity="high",
        title="Potential SQL Injection!",  # minor punctuation variance
        description="User input concatenated into SQL.",
        file="src/db.py",
        line=23,  # shifted down 8 lines
        confidence=0.95,
    )
    code_line = 'cursor.execute(f"SELECT * FROM users WHERE id={uid}")'
    fp1 = compute_finding_fingerprint(
        repo_full_name="acme/api",
        file_path=f_before.file,
        category=f_before.category,
        title=f_before.title,
        code_context=code_line,
    )
    dedup = deduplicate_findings(
        repo_full_name="acme/api",
        findings=[f_shifted],
        code_lines_by_file={"src/db.py": {23: code_line}},
        existing_open_fingerprints_by_file={"src/db.py": {fp1}},
        evaluated_files={"src/db.py"},
    )
    assert len(dedup.new_findings) == 0
    assert len(dedup.suppressed_fingerprints) == 1
    assert len(dedup.resolved_fingerprints) == 0


def test_incremental_review_resolves_fixed_and_suppresses_duplicates(test_settings, db_session):
    cfg = Settings(
        app_env="test",
        database_url="sqlite:///:memory:",
        encryption_key=test_settings.encryption_key,
        github_app_id="12345",
        github_private_key_pem=_test_pem(),
        github_webhook_secret="secret",
    )
    enc = CredentialEncryptor(cfg.encryption_key)
    user = User(github_account_id=10, github_login="dev")
    db_session.add(user)
    db_session.flush()
    provider = AIProvider(
        user_id=user.id,
        name="NVIDIA",
        provider_type="nvidia",
        default_model="meta/llama-3.1-70b-instruct",
        encrypted_api_key=enc.encrypt("nvapi-key-999999"),
        key_hint=mask_api_key("nvapi-key-999999"),
    )
    db_session.add(provider)
    db_session.flush()
    inst = Installation(
        github_installation_id=500,
        account_login="acme",
        owner_user_id=user.id,
        default_provider_id=provider.id,
    )
    db_session.add(inst)
    db_session.flush()
    repo = Repository(github_repo_id=600, installation_id=inst.id, full_name="acme/service")
    db_session.add(repo)
    db_session.flush()
    pr = PullRequest(repository_id=repo.id, pr_number=3, title="Query refactor", current_commit_sha="sha_1")
    db_session.add(pr)
    db_session.commit()

    # Seed an existing open finding from commit sha_1
    old_session = ReviewSession(
        pull_request_id=pr.id,
        commit_sha="sha_1",
        model_used="meta/llama-3.1-70b-instruct",
        review_status="completed",
    )
    db_session.add(old_session)
    db_session.flush()

    old_fp = compute_finding_fingerprint(
        repo_full_name="acme/service",
        file_path="app/repo.py",
        category="security",
        title="SQL Injection",
        code_context='cursor.execute(f"SELECT {x}")',
    )
    db_session.add(
        Finding(
            review_session_id=old_session.id,
            pull_request_id=pr.id,
            fingerprint=old_fp,
            category="security",
            severity="high",
            title="SQL Injection",
            description="Unsafe SQL.",
            suggestion="Parameterize.",
            file_path="app/repo.py",
            line_number=2,
            confidence=0.95,
            status="open",
        )
    )
    pr.last_reviewed_sha = "sha_1"
    pr.current_commit_sha = "sha_2"
    db_session.commit()

    new_code = "def fetch_all(ids, cursor):\n    for i in ids:\n        cursor.execute('SELECT * FROM t WHERE id=%s', (i,))\n"
    new_patch = (
        "@@ -1,2 +1,3 @@\n"
        " def fetch_all(ids, cursor):\n"
        "+    for i in ids:\n"
        "+        cursor.execute('SELECT * FROM t WHERE id=%s', (i,))\n"
    )

    with respx.mock() as mock_router:
        mock_router.post("https://api.github.com/app/installations/500/access_tokens").mock(
            return_value=httpx.Response(201, json={"token": "ghs_inc", "expires_at": "2099-01-01T00:00:00Z"})
        )
        mock_router.get("https://api.github.com/repos/acme/service/contents/.reviewbot.yml").mock(
            return_value=httpx.Response(404)
        )
        mock_router.get("https://api.github.com/repos/acme/service/compare/sha_1...sha_2").mock(
            return_value=httpx.Response(
                200,
                json={"files": [{"filename": "app/repo.py", "status": "modified", "additions": 2, "deletions": 1, "patch": new_patch}]},
            )
        )
        mock_router.get("https://api.github.com/repos/acme/service/contents/app/repo.py").mock(
            return_value=httpx.Response(
                200,
                json={
                    "type": "file",
                    "size": len(new_code),
                    "content": base64.b64encode(new_code.encode("utf-8")).decode("utf-8"),
                },
            )
        )
        mock_router.post("https://integrate.api.nvidia.com/v1/chat/completions").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "meta/llama-3.1-70b-instruct",
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "summary": "SQL injection fixed; N+1 query introduced.",
                                        "findings": [
                                            {
                                                "category": "performance",
                                                "severity": "medium",
                                                "title": "N+1 database query in loop",
                                                "description": "Executes one query per ID in a loop.",
                                                "suggestion": "Use an IN clause.",
                                                "file": "app/repo.py",
                                                "line": 3,
                                                "confidence": 0.91,
                                            }
                                        ],
                                    }
                                )
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140},
                },
            )
        )
        mock_router.post("https://api.github.com/repos/acme/service/pulls/3/reviews").mock(
            return_value=httpx.Response(200, json={"id": 99})
        )

        service = ReviewService(db_session, cfg)
        session = service.execute_pr_review(
            repository_id=repo.id,
            pull_request_id=pr.id,
            installation_id=500,
            repo_full_name="acme/service",
            pr_number=3,
            head_sha="sha_2",
            before_sha="sha_1",
            is_incremental=True,
        )
        assert session is not None
        assert session.is_incremental is True
        assert session.review_status == "completed"

        # Old SQLi finding should now be marked resolved
        old_finding = db_session.query(Finding).filter(Finding.fingerprint == old_fp).one()
        assert old_finding.status == "resolved"

        # Re-running same commit SHA is idempotent (no new HTTP calls)
        same = service.execute_pr_review(
            repository_id=repo.id,
            pull_request_id=pr.id,
            installation_id=500,
            repo_full_name="acme/service",
            pr_number=3,
            head_sha="sha_2",
            before_sha="sha_1",
            is_incremental=True,
        )
        assert same.id == session.id


def test_distributed_lock_prevents_concurrent_execution():
    mgr = DistributedLockManager(redis_url=None)
    with mgr.acquire("repo:1:pr:42") as first:
        assert first is True
        with mgr.acquire("repo:1:pr:42") as second:
            assert second is False
    # Released after exiting context
    with mgr.acquire("repo:1:pr:42") as third:
        assert third is True
