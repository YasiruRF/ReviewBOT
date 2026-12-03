import base64
import json

import httpx
import respx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config.settings import Settings
from app.github.diffs import parse_patch_right_lines, should_skip_file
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


def _test_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")


def test_unified_diff_parser_and_skip_rules():
    patch = """@@ -10,3 +10,5 @@ def pay(user_id):
     total = 100
-    query = "SELECT 1"
+    query = f"SELECT * FROM users WHERE id = {user_id}"
+    cursor.execute(query)
     return total
"""
    valid = parse_patch_right_lines(patch)
    assert 10 in valid
    assert 11 in valid
    assert "SELECT * FROM users" in valid[11]
    assert 12 in valid
    assert 13 in valid
    assert 9 not in valid

    assert should_skip_file("package-lock.json") is True
    assert should_skip_file("assets/logo.png") is True
    assert should_skip_file("src/payment/service.py") is False


def test_e2e_mocked_pr_review_inline_and_unmappable_fallback(test_settings, db_session):
    pem = _test_pem()
    cfg = Settings(
        app_env="test",
        database_url="sqlite:///:memory:",
        encryption_key=test_settings.encryption_key,
        github_app_id="12345",
        github_private_key_pem=pem,
        github_webhook_secret="secret",
    )

    enc = CredentialEncryptor(cfg.encryption_key)
    user = User(github_account_id=1, github_login="sherlock")
    db_session.add(user)
    db_session.flush()

    provider = AIProvider(
        user_id=user.id,
        name="NVIDIA NIM",
        provider_type="nvidia",
        default_model="meta/llama-3.1-70b-instruct",
        encrypted_api_key=enc.encrypt("nvapi-test-key-123456"),
        key_hint=mask_api_key("nvapi-test-key-123456"),
    )
    db_session.add(provider)
    db_session.flush()

    inst = Installation(
        github_installation_id=777,
        account_login="acme",
        account_type="Organization",
        owner_user_id=user.id,
        default_provider_id=provider.id,
    )
    db_session.add(inst)
    db_session.flush()

    repo = Repository(
        github_repo_id=888,
        installation_id=inst.id,
        full_name="acme/payments",
    )
    db_session.add(repo)
    db_session.flush()

    pr = PullRequest(
        repository_id=repo.id,
        pr_number=12,
        title="Add payment lookup",
        current_commit_sha="sha_head_1",
    )
    db_session.add(pr)
    db_session.commit()

    sample_code = "\n".join(
        [
            "def lookup_payment(cursor, user_id):",
            '    query = f"SELECT * FROM payments WHERE user_id = {user_id}"',
            "    cursor.execute(query)",
            "    return cursor.fetchone()",
        ]
    )
    sample_patch = (
        "@@ -1,2 +1,4 @@\n"
        " def lookup_payment(cursor, user_id):\n"
        '+    query = f"SELECT * FROM payments WHERE user_id = {user_id}"\n'
        "+    cursor.execute(query)\n"
        "     return cursor.fetchone()\n"
    )

    published_payloads = []

    with respx.mock(assert_all_called=True) as mock_router:
        mock_router.post("https://api.github.com/app/installations/777/access_tokens").mock(
            return_value=httpx.Response(201, json={"token": "ghs_test", "expires_at": "2099-01-01T00:00:00Z"})
        )
        mock_router.get("https://api.github.com/repos/acme/payments/contents/.reviewbot.yml").mock(
            return_value=httpx.Response(404)
        )
        mock_router.get("https://api.github.com/repos/acme/payments/pulls/12/files").mock(
            return_value=httpx.Response(
                200,
                json=[
                    {
                        "filename": "src/payments.py",
                        "status": "modified",
                        "additions": 2,
                        "deletions": 0,
                        "patch": sample_patch,
                    }
                ],
            )
        )
        mock_router.get("https://api.github.com/repos/acme/payments/contents/src/payments.py").mock(
            return_value=httpx.Response(
                200,
                json={
                    "type": "file",
                    "size": len(sample_code),
                    "content": base64.b64encode(sample_code.encode("utf-8")).decode("utf-8"),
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
                                        "summary": "Critical SQL injection detected in payment lookup.",
                                        "findings": [
                                            {
                                                "category": "security",
                                                "severity": "high",
                                                "title": "Potential SQL Injection",
                                                "description": "User input is directly interpolated into SQL.",
                                                "why_it_matters": "Allows arbitrary SQL execution.",
                                                "suggestion": "Use parameterized queries.",
                                                "file": "src/payments.py",
                                                "line": 2,
                                                "confidence": 0.98,
                                            },
                                            {
                                                "category": "logic",
                                                "severity": "medium",
                                                "title": "Unmappable line outside hunk",
                                                "description": "Issue reported on line 99 outside diff hunk.",
                                                "suggestion": "Verify caller null handling.",
                                                "file": "src/payments.py",
                                                "line": 99,
                                                "confidence": 0.85,
                                            },
                                        ],
                                    }
                                )
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 210, "completion_tokens": 90, "total_tokens": 300},
                },
            )
        )

        def _capture_review(request: httpx.Request) -> httpx.Response:
            published_payloads.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, json={"id": 555})

        mock_router.post("https://api.github.com/repos/acme/payments/pulls/12/reviews").mock(
            side_effect=_capture_review
        )

        service = ReviewService(db_session, cfg)
        session = service.execute_pr_review(
            repository_id=repo.id,
            pull_request_id=pr.id,
            installation_id=777,
            repo_full_name="acme/payments",
            pr_number=12,
            head_sha="sha_head_1",
        )

    assert session is not None
    assert session.review_status == "completed"
    assert session.total_tokens == 300
    assert len(published_payloads) == 1
    review_post = published_payloads[0]
    assert review_post["event"] == "COMMENT"  # Never auto-approves
    assert len(review_post["comments"]) == 1  # Line 2 inline; line 99 moved to summary
    assert review_post["comments"][0]["line"] == 2
    assert "[HIGH] Potential SQL Injection" in review_post["comments"][0]["body"]
    assert "Additional findings (outside diff hunks)" in review_post["body"]
    assert db_session.query(Finding).count() == 2
    assert db_session.query(ReviewSession).count() == 1
