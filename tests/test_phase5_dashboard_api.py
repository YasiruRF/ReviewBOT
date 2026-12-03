from app.models.entities import (
    AIProvider,
    Finding,
    Installation,
    PullRequest,
    Repository,
    ReviewSession,
    User,
)
from app.security.auth import create_access_token
from app.security.encryption import CredentialEncryptor, mask_api_key


def test_dashboard_overview_repos_and_tenant_isolation(client, test_settings, db_session):
    enc = CredentialEncryptor(test_settings.encryption_key)
    alice = User(github_account_id=101, github_login="alice")
    bob = User(github_account_id=202, github_login="bob")
    db_session.add_all([alice, bob])
    db_session.flush()

    alice_prov = AIProvider(
        user_id=alice.id,
        name="Alice NVIDIA",
        provider_type="nvidia",
        default_model="meta/llama-3.1-70b-instruct",
        encrypted_api_key=enc.encrypt("nvapi-alice-secret-1111"),
        key_hint=mask_api_key("nvapi-alice-secret-1111"),
    )
    db_session.add(alice_prov)
    db_session.flush()

    alice_inst = Installation(
        github_installation_id=10001,
        account_login="alice",
        owner_user_id=alice.id,
        default_provider_id=alice_prov.id,
    )
    db_session.add(alice_inst)
    db_session.flush()

    alice_repo = Repository(
        github_repo_id=20001,
        installation_id=alice_inst.id,
        full_name="alice/core",
    )
    db_session.add(alice_repo)
    db_session.flush()

    pr = PullRequest(
        repository_id=alice_repo.id,
        pr_number=5,
        title="Harden auth",
        current_commit_sha="sha_abc",
    )
    db_session.add(pr)
    db_session.flush()

    sess = ReviewSession(
        pull_request_id=pr.id,
        commit_sha="sha_abc",
        model_used="meta/llama-3.1-70b-instruct",
        review_status="completed",
        summary_text="Found 1 high issue.",
        total_tokens=420,
        execution_duration_ms=850,
    )
    db_session.add(sess)
    db_session.flush()

    db_session.add(
        Finding(
            review_session_id=sess.id,
            pull_request_id=pr.id,
            fingerprint="fp-123",
            category="security",
            severity="high",
            title="Weak token check",
            description="Use hmac.compare_digest.",
            suggestion="Switch to constant-time comparison.",
            file_path="app/auth.py",
            line_number=18,
            confidence=0.94,
            status="open",
            posted_inline=True,
        )
    )
    db_session.commit()

    alice_token = create_access_token(alice.id, alice.github_login, test_settings)
    bob_token = create_access_token(bob.id, bob.github_login, test_settings)

    # Alice sees her overview, repo, and review session
    r_ov = client.get("/api/v1/dashboard/overview", headers={"Authorization": f"Bearer {alice_token}"})
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert ov["installed_repositories"] == 1
    assert ov["total_reviews"] == 1
    assert ov["total_findings"] == 1
    assert ov["severity_distribution"]["high"] == 1
    assert ov["total_tokens_used"] == 420

    r_rev = client.get(f"/api/v1/reviews/{sess.id}", headers={"Authorization": f"Bearer {alice_token}"})
    assert r_rev.status_code == 200
    assert r_rev.json()["repo_full_name"] == "alice/core"
    assert len(r_rev.json()["findings"]) == 1

    # Bob must NOT see Alice's repositories or review sessions (strict tenant isolation)
    r_bob_repos = client.get("/api/v1/repositories", headers={"Authorization": f"Bearer {bob_token}"})
    assert r_bob_repos.status_code == 200
    assert r_bob_repos.json() == []

    r_bob_rev = client.get(f"/api/v1/reviews/{sess.id}", headers={"Authorization": f"Bearer {bob_token}"})
    assert r_bob_rev.status_code == 404
