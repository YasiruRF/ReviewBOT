import httpx
import jwt
import respx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.api.routes.webhooks import set_review_dispatcher
from app.config.logging import redact_secrets
from app.config.settings import Settings
from app.github.authentication import GitHubAppAuth
from app.models.entities import Installation, PullRequest, Repository
from app.security.encryption import CredentialEncryptor, EncryptionError, mask_api_key
from tests.conftest import sign_github_payload


def _generate_test_rsa_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")


def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"


def test_credential_encryption_and_masking(test_settings):
    enc = CredentialEncryptor(test_settings.encryption_key)
    secret = "nvapi-SuperSecretKey1234567890"
    cipher = enc.encrypt(secret)
    assert cipher != secret
    assert "SuperSecret" not in cipher
    assert enc.decrypt(cipher) == secret
    assert mask_api_key(secret) == "nvapi-...7890"

    # Wrong key must fail
    other = CredentialEncryptor("another-passphrase")
    try:
        other.decrypt(cipher)
        assert False, "Expected EncryptionError"
    except EncryptionError:
        pass


def test_log_secret_redaction():
    msg = "Failed calling provider with key nvapi-abc1234567890XYZ and Bearer eyJhbGciOiJIUzI1NiJ9.abc.def"
    redacted = redact_secrets(msg)
    assert "nvapi-abc1234567890XYZ" not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "[REDACTED]" in redacted


def test_github_app_jwt_and_installation_token():
    pem = _generate_test_rsa_pem()
    cfg = Settings(github_app_id="98765", github_private_key_pem=pem)
    with respx.mock(base_url="https://api.github.com") as router:
        router.post("/app/installations/42/access_tokens").mock(
            return_value=httpx.Response(
                201,
                json={"token": "ghs_mocked_token_123", "expires_at": "2099-01-01T00:00:00Z"},
            )
        )
        auth = GitHubAppAuth(cfg)
        token_jwt = auth.generate_app_jwt()
        unverified = jwt.decode(token_jwt, options={"verify_signature": False})
        assert unverified["iss"] == "98765"

        inst_token = auth.get_installation_token(42)
        assert inst_token == "ghs_mocked_token_123"
        # Second call hits cache (no extra HTTP call)
        assert auth.get_installation_token(42) == "ghs_mocked_token_123"
        assert router.calls.call_count == 1


def test_webhook_rejects_invalid_signature(client):
    resp = client.post(
        "/webhooks/github",
        content=b'{"zen":"ok"}',
        headers={
            "X-GitHub-Event": "ping",
            "X-GitHub-Delivery": "deliv-invalid-1",
            "X-Hub-Signature-256": "sha256=deadbeef",
        },
    )
    assert resp.status_code == 401


def test_webhook_installation_and_pr_trigger_and_dedup(client, test_settings, db_session):
    dispatched = []
    set_review_dispatcher(lambda job: dispatched.append(job))

    # 1. Installation created
    inst_payload = {
        "action": "created",
        "installation": {"id": 1001, "account": {"login": "acme", "type": "Organization"}},
        "repositories": [{"id": 5001, "full_name": "acme/payments", "default_branch": "main"}],
    }
    raw, sig = sign_github_payload(inst_payload, test_settings.github_webhook_secret)
    r1 = client.post(
        "/webhooks/github",
        content=raw,
        headers={
            "X-GitHub-Event": "installation",
            "X-GitHub-Delivery": "deliv-inst-1",
            "X-Hub-Signature-256": sig,
        },
    )
    assert r1.status_code == 202
    assert db_session.query(Installation).count() == 1
    assert db_session.query(Repository).count() == 1

    # 2. Duplicate delivery is ignored
    r_dup = client.post(
        "/webhooks/github",
        content=raw,
        headers={
            "X-GitHub-Event": "installation",
            "X-GitHub-Delivery": "deliv-inst-1",
            "X-Hub-Signature-256": sig,
        },
    )
    assert r_dup.status_code == 202
    assert r_dup.json()["status"] == "duplicate"

    # 3. Pull Request opened triggers review dispatch
    pr_payload = {
        "action": "opened",
        "installation": {"id": 1001},
        "repository": {
            "id": 5001,
            "full_name": "acme/payments",
            "default_branch": "main",
            "owner": {"login": "acme", "type": "Organization"},
        },
        "pull_request": {
            "number": 7,
            "title": "Add payment retry logic",
            "draft": False,
            "head": {"sha": "abc123def456"},
            "base": {"sha": "000111222333"},
        },
    }
    raw_pr, sig_pr = sign_github_payload(pr_payload, test_settings.github_webhook_secret)
    r2 = client.post(
        "/webhooks/github",
        content=raw_pr,
        headers={
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": "deliv-pr-1",
            "X-Hub-Signature-256": sig_pr,
        },
    )
    assert r2.status_code == 202
    assert r2.json()["status"] == "dispatched"
    assert len(dispatched) == 1
    assert dispatched[0]["pr_number"] == 7
    assert dispatched[0]["head_sha"] == "abc123def456"
    assert db_session.query(PullRequest).count() == 1
