# ReviewBot — Setup, Local Testing & Cloud Deployment Guide

This guide walks you through setting up **ReviewBot** end-to-end: creating the GitHub App, configuring environment secrets, running locally or deploying to the cloud, connecting your **NVIDIA NIM** API key (BYOK), and running your first automated Pull Request review.

---

## 1. Prerequisites

- **GitHub account** (to create and install the GitHub App)
- **NVIDIA API key** from [build.nvidia.com](https://build.nvidia.com/) (NVIDIA API Catalog / NIM)
- **Local dev (optional):** Python 3.12+, Node.js 20+, Docker & Docker Compose

---

## 2. Create & Configure the GitHub App

1. Open **GitHub → Settings → Developer settings → GitHub Apps → New GitHub App**.
2. Fill in the basic details:
   - **GitHub App name:** e.g. `ReviewBot` (must be globally unique on GitHub, e.g. `ReviewBot-<your-handle>`)
   - **Homepage URL:** your dashboard URL (e.g. `http://localhost:3000` for local testing, or your deployed dashboard URL)
   - **Webhook URL:**
     - **Cloud:** `https://<your-api-domain>/webhooks/github`
     - **Local testing:** your `https://smee.io/<channel>` URL (see Section 4)
   - **Webhook secret:** generate a strong random string:
     ```bash
     python3 -c "import secrets; print(secrets.token_hex(32))"
     ```
3. Set **Repository Permissions** (minimum required — ReviewBot never modifies source code):
   - **Contents:** `Read-only`
   - **Pull requests:** `Read and write`
   - **Metadata:** `Read-only` *(selected automatically)*
4. Under **Subscribe to events**, check:
   - `Installation`
   - `Installation repositories`
   - `Pull request`
   - `Pull request review`
   - `Pull request review comment`
   - `Push`
5. Click **Create GitHub App**.
6. On the App's settings page:
   - Copy the **App ID** (`GITHUB_APP_ID`).
   - Scroll to **Private keys** → click **Generate a private key** (downloads a `.pem` file).
   - *(Optional, for Dashboard GitHub OAuth)* Copy **Client ID** and generate a **Client Secret**.
7. Click **Install App** in the left sidebar and install it on one or more target repositories.

---

## 3. Generate Secrets & Configure `.env`

Copy the example environment file:
```bash
cp .env.example .env
```

Generate the required cryptographic secrets:
```bash
# 1. ENCRYPTION_KEY (Fernet key for encrypting BYOK API keys at rest)
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# 2. JWT_SECRET_KEY (for Dashboard auth tokens)
python3 -c "import secrets; print(secrets.token_hex(32))"

# 3. ADMIN_API_KEY (for MVP/headless API & Dashboard login)
python3 -c "import secrets; print(secrets.token_hex(24))"
```

Format your downloaded GitHub App `.pem` private key onto a single line for `.env`:
```bash
python3 -c 'print(open("your-app.private-key.pem").read().replace("\n", "\\n"))'
```

Populate `.env` with:
```env
ENCRYPTION_KEY=<generated-fernet-key>
JWT_SECRET_KEY=<generated-jwt-secret>
ADMIN_API_KEY=<generated-admin-key>

GITHUB_APP_ID=<your-github-app-id>
GITHUB_WEBHOOK_SECRET=<your-webhook-secret>
GITHUB_PRIVATE_KEY_PEM="-----BEGIN RSA PRIVATE KEY-----\n...\n-----END RSA PRIVATE KEY-----\n"
```

> **Security Note:** Never commit `.env` or `.pem` files to Git. Both are ignored by `.gitignore`.

---

## 4. Running Locally (Live Webhook Testing)

### Option A: Fast Local Mode (SQLite + Eager Reviews, No Docker)
In `.env`, set:
```env
DATABASE_URL=sqlite:///./reviewbot_dev.db
EAGER_REVIEWS=true
```

Start the **Backend API**:
```bash
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Start the **Dashboard** (in a second terminal):
```bash
cd dashboard
npm install
npm run dev
```

Start the **Webhook Tunnel** (in a third terminal) using your channel from [smee.io](https://smee.io/):
```bash
npx smee-client --url https://smee.io/<your-channel> --target http://localhost:8000/webhooks/github
```

### Option B: Full Local Stack (PostgreSQL + Redis + Celery Worker via Docker)
In `.env`, set `EAGER_REVIEWS=false`, then run:
```bash
docker compose up --build -d
docker compose exec api alembic upgrade head
```

---

## 5. Deploying to the Cloud

ReviewBot requires 5 components in production:
1. **API Service** (`Dockerfile` → `uvicorn app.main:app --host 0.0.0.0 --port 8000`)
2. **Celery Worker** (`Dockerfile` → `celery -A app.workers.celery_app:celery_app worker --loglevel=info`)
3. **PostgreSQL 16** (`DATABASE_URL`)
4. **Redis 7** (`REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`)
5. **Next.js Dashboard** (`dashboard/` → `npm run build && npm run start`, with `NEXT_PUBLIC_API_BASE_URL=https://<your-api-domain>`)

### Deploying on Railway or Render
1. Connect your GitHub repository to **Railway** or **Render**.
2. Provision managed **PostgreSQL** and **Redis** add-ons.
3. Create the **API** web service from the root `Dockerfile`:
   - Add all environment variables from Section 3 + `CORS_ORIGINS=https://<your-dashboard-domain>`.
   - Run `alembic upgrade head` on release/deploy.
4. Create the **Worker** background service from the same root `Dockerfile` with start command:
   ```bash
   celery -A app.workers.celery_app:celery_app worker --loglevel=info --concurrency=4
   ```
5. Create the **Dashboard** web service (or deploy `dashboard/` to **Vercel**):
   - Set `NEXT_PUBLIC_API_BASE_URL=https://<your-api-domain>`.
6. Update your **GitHub App Webhook URL** to `https://<your-api-domain>/webhooks/github`.

### Deploying on a Single VPS (Docker Compose + Caddy)
1. Clone the repo onto your server and configure `.env` (with `EAGER_REVIEWS=false`).
2. Start the backend stack:
   ```bash
   docker compose up -d --build
   docker compose exec api alembic upgrade head
   ```
3. Run the dashboard (`cd dashboard && npm ci && npm run build && npm run start`) and put **Caddy** or **Nginx** in front for automatic HTTPS on your API and Dashboard domains.

---

## 6. Connect Your NVIDIA API Key (BYOK)

1. Open the Dashboard (`http://localhost:3000` or your deployed URL).
2. Go to **Settings** → enter your `ADMIN_API_KEY` and click **Save Credentials**.
3. Go to **AI Providers**:
   - **Display Name:** `NVIDIA NIM`
   - **Provider Type:** `NVIDIA NIM / API Catalog`
   - **API Key:** your `nvapi-...` key (encrypted immediately with Fernet; never stored in plaintext)
   - **Default Model:** e.g. `meta/llama-3.1-70b-instruct`
   - **Base URL:** `https://integrate.api.nvidia.com/v1`
   - Click **Save Provider**, then click **Test Connection** to verify credentials and model availability.
4. Go back to **Settings → GitHub Installations** and select your NVIDIA provider as the installation's default provider (or assign per-repository overrides under **Repositories**).

---

## 7. Add `.reviewbot.yml` & Test on a Pull Request

Add a `.reviewbot.yml` file to the root of any installed repository (optional — ReviewBot uses sensible defaults if omitted):

```yaml
version: 1

review:
  enabled: true
  auto_review: true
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

### Triggering Your First Live Review
1. Open a Pull Request on an installed repository with a code change.
2. ReviewBot receives the `pull_request` (`opened`) webhook, verifies the HMAC signature, fetches the diff + surrounding code, calls NVIDIA NIM, validates the structured JSON response, and publishes inline comments + a concise PR summary.
3. Push a follow-up commit fixing one issue: ReviewBot runs an **incremental review**, suppresses duplicate findings, and marks resolved issues automatically.
4. Inspect token usage, findings, and execution timing in the Dashboard under **Overview** and **Review History**.

---

## 8. Running Automated Tests

All tests use mocked GitHub and NVIDIA responses (zero paid API calls):

```bash
# Backend tests (unit, integration, security, E2E)
.venv/bin/pytest -v

# Backend lint
.venv/bin/ruff check app tests

# Dashboard typecheck & build
cd dashboard && npm run typecheck && npm run build
```

---

## 9. Troubleshooting

| Symptom | Cause & Fix |
|---|---|
| Webhook returns `401 Invalid webhook signature` | `GITHUB_WEBHOOK_SECRET` in `.env` does not match the secret configured in your GitHub App settings. |
| PR status shows `skipped_no_provider` | No active AI provider is bound to the installation or repository. Bind one in **Settings** or **Repositories**. |
| PR status shows `failed_config` | `.reviewbot.yml` has invalid YAML syntax or an unsupported key. Check the error message in **Review History**. |
| Dashboard shows `Authentication required` | Enter your `ADMIN_API_KEY` in **Settings** (or complete GitHub OAuth login). |
| `401` or `502` on Provider Test Connection | Verify your NVIDIA API key and that `base_url` is `https://integrate.api.nvidia.com/v1`. |
