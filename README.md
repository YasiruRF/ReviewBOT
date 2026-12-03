# ReviewBot

**Install it. Connect your AI provider. Let it review your code.**

ReviewBot is a provider-independent, Bring Your Own Key (BYOK) AI-powered GitHub Pull Request review application inspired by Dependabot's integration model.

---

## Features Implemented (Phases 1–5)

- **GitHub App Integration (`app/github/`)**: Short-lived GitHub App installation tokens (RS256 JWT), HMAC-SHA256 webhook verification, delivery deduplication, diff/context retrieval, and non-invasive PR reviews (`event: COMMENT` only).
- **Provider-Independent AI Layer (`app/providers/`)**: Abstract `BaseAIProvider` + `ProviderRegistry` + **NVIDIA NIM** (`https://integrate.api.nvidia.com/v1`) with configurable models, exponential backoff retries, timeouts, token accounting, and server-side connection tests.
- **Review Engine (`app/engine/`)**: Independent of GitHub and AI providers. Supports all 6 review categories (`logic`, `security`, `performance`, `architecture`, `standards`, `documentation`), nonce-delimited prompt-injection boundaries, strict Pydantic output normalization, line-independent finding fingerprinting, and `.reviewbot.yml` validation.
- **Reliability & Incremental Reviews (`app/workers/`)**: Celery + Redis background workers, distributed PR locks, commit-level idempotency, incremental `before...after` reviews on `synchronize`, duplicate suppression, and automatic finding resolution.
- **Web Dashboard (`dashboard/`)**: Next.js (App Router) + TypeScript + Tailwind CSS with Overview, Repositories, AI Providers (BYOK), Review History, and Settings.

---

## Quick Start

### 1. Configure Environment
```bash
cp .env.example .env
# Generate a Fernet encryption key for BYOK credentials:
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```
Set `ENCRYPTION_KEY`, `JWT_SECRET_KEY`, `ADMIN_API_KEY`, and your GitHub App credentials (`GITHUB_APP_ID`, `GITHUB_PRIVATE_KEY_PEM`, `GITHUB_WEBHOOK_SECRET`) in `.env`.

### 2. Run with Docker Compose
```bash
docker compose up --build
```
Apply database migrations:
```bash
alembic upgrade head
```

### 3. Run Locally (Development)
**Backend:**
```bash
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/uvicorn app.main:app --reload
```
**Celery Worker (requires Redis):**
```bash
.venv/bin/celery -A app.workers.celery_app:celery_app worker --loglevel=info
```
**Dashboard:**
```bash
cd dashboard
npm install
npm run dev
```

---

## Repository Configuration (`.reviewbot.yml`)

Place `.reviewbot.yml` in the root of any installed repository:

```yaml
version: 1

review:
  enabled: true
  auto_review: true
  # Optional model override; defaults to the installation/repo provider's default model
  # model: meta/llama-3.1-70b-instruct

  minimum_severity: low

  categories:
    logic: true
    security: true
    performance: true
    architecture: true
    standards: true
    documentation: false

  behaviour:
    inline_comments: true
    summary: true
    incremental_reviews: true
    approve_pull_requests: false

  languages:
    - python
    - java
    - cpp
    - javascript
    - typescript

  limits:
    maximum_findings: 20
    maximum_files_per_review: 50
```

---

## Testing

**Backend (unit, integration, security, E2E — zero paid API calls):**
```bash
.venv/bin/pytest -v
```

**Dashboard (TypeScript check + production build):**
```bash
cd dashboard
npm run typecheck
npm run build
```

---

## Documentation
- [MASTER_SPEC.md](MASTER_SPEC.md) — Full product specification
- [docs/ARCHITECTURE_AND_PLAN.md](docs/ARCHITECTURE_AND_PLAN.md) — Red Team / Blue Team security review & architecture
- [docs/IMPLEMENTATION_CHECKLIST.md](docs/IMPLEMENTATION_CHECKLIST.md) — Phased implementation checklist
