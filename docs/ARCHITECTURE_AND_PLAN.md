# ReviewBot — Red Team / Blue Team Analysis & Hardened Architecture

## 1. Red Team vs. Blue Team Plan Review

Before writing application code, the 5-phase plan was subjected to an adversarial Red Team / Blue Team review. Every mitigation below is baked directly into Phases 1–5.

| # | Red Team Attack / Failure Mode | Blue Team Mitigation (Implemented) |
|---|---|---|
| **1** | **Webhook Spoofing, Replay & Payload DoS**: Timing attacks on HMAC, replaying old signed webhooks, sending 100MB JSON payloads. | Constant-time `hmac.compare_digest` over raw bytes before JSON parsing; request body size limit middleware (5 MB); `X-GitHub-Delivery` UUID deduplication (Redis + in-memory fallback, 24h TTL). |
| **2** | **Prompt Injection via PR Content**: Malicious code comments, PR titles, or filenames instructing the LLM to ignore rules, leak secrets, or approve the PR. | Randomized per-request nonce delimiters around all untrusted repo/PR content; explicit system-level data-vs-instruction separation; API keys never enter engine/prompt layer; strict Pydantic output validation rejecting unknown files/categories/severities. |
| **3** | **Malicious `.reviewbot.yml`**: YAML deserialization gadgets (`!!python/object`), billion-laughs bombs, or bogus config values bypassing limits. | `yaml.safe_load` only; 64 KB file size cap; Pydantic `extra="forbid"` strict schema; global server-side hard caps that `.reviewbot.yml` cannot exceed. |
| **4** | **BYOK Credential Leakage & Cross-Tenant IDOR**: Returning plaintext keys, leaking keys in logs/tracebacks, or User A attaching User B's provider key to User A's repo. | Fernet authenticated encryption (`ENCRYPTION_KEY`, `MultiFernet`-ready) at rest; API only returns masked `key_hint`; structured log redaction filter strips `nvapi-*`, `Bearer *`, `ghs_*`; strict tenant/owner authorization checks on all API routes. |
| **5** | **GitHub Review API Rejection on Unmappable Lines**: LLMs often cite unchanged lines outside diff hunks, causing GitHub to reject the entire review POST. | Unified diff parser extracts exact valid `(path, line)` right-side hunk coordinates. Findings outside valid hunks are cleanly moved into the PR summary's "Additional Findings" section rather than failing the review. |
| **6** | **Credit Burn / OOM on Huge PRs & Race Conditions**: 1,000-file PRs, lockfiles/binaries, or rapid force-pushes launching parallel duplicate reviews. | Default skip list (binaries, lockfiles, minified/vendor files); hard caps on files and diff bytes; per-`(repository_id, pr_number)` distributed lock + commit-SHA idempotency guard. |
| **7** | **Duplicate Findings After Line Shifts**: Naive `(file, line, title)` hashing re-posts identical comments when code shifts down 5 lines. | Line-independent stable fingerprint: `SHA-256(repo_id | file_path | category | normalized_signature | normalized_code_context)`. Open findings in re-evaluated files that disappear are marked `resolved`. |
| **8** | **Dashboard XSS / Secret Exposure**: Rendering untrusted LLM/PR text via `dangerouslySetInnerHTML`, or leaking keys into `NEXT_PUBLIC_*`. | Zero secrets in Next.js; strict CORS allowlist; React-escaped rendering only; server-side provider connection testing. |

---

## 2. Finalized Technical Architecture

- **Backend (`backend/` / `app/`):** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0 (sync engine shared cleanly across FastAPI threadpool and Celery workers), Alembic, PostgreSQL 16, Redis 7, Celery, `httpx`, `PyJWT`, `cryptography`, `PyYAML`.
- **AI Provider Layer (`app/providers/`):** `BaseAIProvider` ABC + `ProviderRegistry` + `NvidiaProvider` (OpenAI-compatible `https://integrate.api.nvidia.com/v1`, configurable model, retries with exponential backoff, timeout, token usage reporting, connection test).
- **Review Engine (`app/engine/`):** Completely decoupled from GitHub and NVIDIA. Includes `.reviewbot.yml` config loader, diff/context builder, prompt-injection-hardened prompt templates for all 6 categories, strict Pydantic response normalizer, line-independent deduplicator, and markdown reporter.
- **GitHub Layer (`app/github/`):** GitHub App JWT + installation token caching, HMAC webhook verifier, PR diff & file context fetcher, unified diff line mapper, and PR review publisher.
- **Dashboard (`dashboard/`):** Next.js (App Router), TypeScript, Tailwind CSS. Sections: Overview, Repositories, Providers (BYOK key + model + connection test), Review History (sessions + findings), Settings. Connected to FastAPI `/api/v1/*` with GitHub OAuth / JWT auth.
