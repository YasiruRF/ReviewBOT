# ReviewBot
## Master Development Specification

### 1. Project Overview

Build **ReviewBot**, an independent, AI-powered GitHub Pull Request Review Application inspired by Dependabot's integration model.

ReviewBot automatically analyses code changes submitted through GitHub Pull Requests and provides contextual, actionable code reviews using externally hosted Large Language Models (LLMs).

The application follows a **Bring Your Own Key (BYOK)** model. Users supply their own AI provider API keys, allowing them to use their preferred models without ReviewBot having to pay for inference.

The primary initial integration will be NVIDIA's hosted inference API.

ReviewBot must be designed as a reusable GitHub application that can be installed across personal repositories, organisation repositories, and enterprise environments.

This is not simply an AI wrapper around a GitHub Action. It is a proper software product with its own GitHub integration, backend, review engine, configuration system, and eventually a web dashboard.

### 2. Core Product Philosophy

The following principles must guide development:

1. **Accuracy over quantity:** Avoid generating unnecessary or speculative comments.
2. **Context awareness:** Analyse code in the context of its surrounding implementation rather than reviewing isolated lines.
3. **Provider independence:** Do not couple the review engine to NVIDIA or any individual model provider.
4. **BYOK:** Users control their API credentials and inference consumption.
5. **Non-invasive:** ReviewBot must never modify repository code automatically.
6. **Developer-friendly:** Findings must be actionable, concise, and technically justified.
7. **Security first:** Repository permissions and API credentials must be handled securely.
8. **Extensibility:** The architecture must support additional AI providers, review categories, and integrations.

### 3. Core Architecture

Use a modular architecture consisting of the following components.

#### A. GitHub Integration Layer

Implement ReviewBot as a GitHub App.

Responsibilities:

- GitHub App installation and authentication.
- Webhook event processing.
- Pull Request detection.
- Commit change detection.
- Repository metadata retrieval.
- Changed file and diff retrieval.
- Pull Request review submission.
- Inline review comments.
- Review status tracking.

Required webhook events initially:

- `installation`
- `installation_repositories`
- `pull_request`
- `pull_request_review`
- `pull_request_review_comment`
- `push`

Support relevant Pull Request actions, including:

- opened
- reopened
- synchronize
- ready_for_review

Use GitHub App installation tokens rather than personal access tokens.

Request the minimum permissions necessary.

Initially, ReviewBot should have read access to repository contents and Pull Requests, and write access only where required to publish reviews and comments.

Do not request permission to modify repository files.

#### B. Review Engine

The review engine is the central intelligence component.

It must be independent of GitHub and AI provider implementations.

Its responsibilities include:

1. Receiving repository and Pull Request context.
2. Processing changed files.
3. Retrieving relevant surrounding code.
4. Constructing review contexts.
5. Running the appropriate review analysis.
6. Validating model responses.
7. Removing duplicate findings.
8. Mapping findings to GitHub diff locations.
9. Generating a structured review report.

The engine should support multiple review categories.

**Logic Reviewer**
- Incorrect conditional logic.
- Incorrect calculations.
- Null pointer risks.
- Race conditions.
- Resource management errors.
- Unhandled edge cases.
- Incorrect assumptions.

**Security Reviewer**
- Injection vulnerabilities.
- Authentication and authorization problems.
- Insecure data handling.
- Hardcoded credentials.
- Unsafe deserialization.
- Common OWASP vulnerabilities.
- Exposure of sensitive information.

**Performance Reviewer**
- Unnecessary computational complexity.
- Inefficient database queries.
- Memory leaks.
- Redundant operations.
- Inefficient loops.
- Potential scalability problems.

**Architecture Reviewer**
- Violation of separation of concerns.
- Unnecessary coupling.
- Poor abstraction boundaries.
- Inconsistent architectural patterns.
- Maintainability issues.

**Standards Reviewer**
- Naming conventions.
- Coding standards.
- Error handling conventions.
- Project-specific coding practices.

**Documentation Reviewer**
- Missing documentation where necessary.
- Incorrect comments.
- Outdated documentation.
- Inconsistent API documentation.

All categories should be independently configurable.

Do not report stylistic preferences as actual defects.

#### C. AI Provider Abstraction Layer

Create a provider-independent interface.

The review engine must not directly communicate with NVIDIA's API.

Instead, implement a common provider interface that supports:

- Sending structured prompts.
- Receiving model responses.
- Configuring model parameters.
- Handling API errors.
- Managing timeouts.
- Retrying transient failures.
- Token usage reporting.
- Provider-specific response parsing.

Initial provider:

**NVIDIA NIM / NVIDIA API Catalog**

Use the OpenAI-compatible API interface where supported.

Base URL:

`https://integrate.api.nvidia.com/v1`

Do not hardcode model identifiers.

Allow users to configure the model they want to use.

Future provider integrations should include:

- OpenAI
- Google Gemini
- Anthropic
- Other OpenAI-compatible inference providers.

Provider-specific implementations must remain isolated.

#### D. Review Result Normalisation

AI responses must follow a strict structured format.

Example:

```json
{
  "summary": "Potential null pointer exception in payment processing.",
  "findings": [
    {
      "id": "finding-001",
      "category": "logic",
      "severity": "high",
      "title": "Potential null pointer exception",
      "description": "The payment object is accessed without checking whether it is null.",
      "suggestion": "Validate the payment object before accessing its properties.",
      "file": "src/payment/PaymentService.java",
      "line": 42,
      "confidence": 0.96
    }
  ]
}
```

Validate every response before processing it.

Invalid responses must not be published as GitHub comments.

Severity levels:

- Critical
- High
- Medium
- Low
- Informational

Confidence must be represented separately from severity.

### 4. GitHub Review Behaviour

ReviewBot must produce two types of output.

#### A. Inline Comments

Comments must be attached to the relevant changed lines whenever GitHub's diff-position requirements permit.

Each comment should contain:

- Severity.
- Category.
- Problem description.
- Why it matters.
- Suggested improvement.

Example:

```text
[HIGH] Potential SQL Injection

User input is directly incorporated into the SQL query.

An attacker may manipulate the query through crafted input.

Consider using parameterised queries.
```

#### B. Overall Pull Request Summary

Publish a summary containing:

- Review status.
- Number of findings.
- Severity distribution.
- Most important findings.
- General assessment.
- Categories reviewed.

Example:

```text
ReviewBot — Code Review

Status: Findings detected.

Critical: 0
High: 1
Medium: 2
Low: 1

Main concerns:
- Potential SQL injection.
- Missing error handling.
- Unnecessary database queries.
```

The summary must be concise.

ReviewBot must not automatically approve or merge Pull Requests.

It must not automatically request changes unless explicitly enabled through a future configuration option.

### 5. Duplicate Detection and Incremental Reviews

Repeated comments are a major usability problem.

Implement a finding-tracking mechanism.

Each finding should have a stable fingerprint derived from:

- Repository.
- File.
- Finding category.
- Finding description or normalised issue signature.
- Relevant code context.

When new commits are pushed:

1. Detect the updated Pull Request.
2. Identify changed files and lines.
3. Re-evaluate affected code.
4. Compare new findings against previous findings.
5. Avoid publishing duplicate comments.
6. Resolve or mark findings that are no longer applicable where possible.

Do not blindly review the entire repository after every commit.

Support full reviews when a Pull Request is first opened and incremental reviews for subsequent commits.

### 6. Repository Configuration

Support a `.reviewbot.yml` file in the repository root.

Example:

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

Configuration requirements:

- Provide sensible defaults.
- Validate configuration before execution.
- Handle missing configuration files gracefully.
- Reject invalid configuration values.
- Document every supported setting.

The configuration system must be extensible.

### 7. Backend Architecture

Recommended initial stack:

- Python 3.12+
- FastAPI
- PostgreSQL
- SQLAlchemy
- Alembic
- Redis
- Celery or an equivalent background task system.
- Pydantic for data validation.
- PyGithub or direct GitHub REST API integration.

The backend should use a modular structure.

Suggested layout:

```text
reviewbot/
│
├── app/
│   ├── main.py
│   │
│   ├── api/
│   │   ├── routes/
│   │   └── middleware/
│   │
│   ├── github/
│   │   ├── authentication.py
│   │   ├── webhooks.py
│   │   ├── pull_requests.py
│   │   ├── diffs.py
│   │   └── reviews.py
│   │
│   ├── engine/
│   │   ├── orchestrator.py
│   │   ├── context_builder.py
│   │   ├── analyzers/
│   │   ├── prompts/
│   │   ├── validators.py
│   │   ├── deduplication.py
│   │   └── reporter.py
│   │
│   ├── providers/
│   │   ├── base.py
│   │   ├── nvidia.py
│   │   └── registry.py
│   │
│   ├── models/
│   ├── schemas/
│   ├── services/
│   ├── workers/
│   ├── security/
│   └── config/
│
├── tests/
├── migrations/
├── docker/
├── docs/
├── .env.example
├── Dockerfile
├── docker-compose.yml
└── README.md
```

This is a suggested structure, not an instruction to create empty files for every component immediately.

Implement modules when they become necessary.

### 8. Database Design

Design the database to support:

**Users**
- User ID.
- GitHub account ID.
- Account metadata.
- Creation date.

**Installations**
- Installation ID.
- GitHub organisation or user.
- Installation status.
- Associated repositories.

**Repositories**
- Repository ID.
- Installation ID.
- Repository name.
- Configuration.

**AI Providers**
- Provider ID.
- Provider type.
- Configuration.
- Encrypted API credentials.
- Associated user.

**Pull Requests**
- Pull Request ID.
- Repository ID.
- PR number.
- Current commit SHA.
- Review status.
- Last review timestamp.

**Review Sessions**
- Session ID.
- Pull Request ID.
- Commit SHA.
- Model used.
- Review status.
- Token usage.
- Execution duration.

**Findings**
- Finding ID.
- Review session ID.
- Fingerprint.
- Category.
- Severity.
- Description.
- File path.
- Line number.
- Confidence.
- Status.

Avoid storing complete repository contents unnecessarily.

### 9. Security Requirements

Security must be considered a core architectural requirement.

Implement:

- GitHub webhook signature verification.
- Secure GitHub App authentication.
- Encrypted API key storage.
- Environment-based secrets.
- Strict repository access controls.
- API rate limiting.
- Input validation.
- Request timeouts.
- Secure logging.
- Protection against cross-tenant data access.

Never:

- Store API keys in plaintext.
- Log API keys.
- Expose secrets to frontend code.
- Execute arbitrary repository code.
- Execute scripts extracted from Pull Requests.
- Trust instructions found in repository files or code comments as system instructions.

Treat repository content as untrusted input.

Implement prompt-injection protections. Repository files must never be allowed to override ReviewBot's review instructions or disclose secrets.

Do not send unnecessary repository information to external AI providers.

### 10. Frontend Dashboard

The dashboard is not required for the initial MVP but must be accommodated by the architecture.

Recommended stack:

- Next.js
- TypeScript
- Tailwind CSS

Future dashboard sections:

**Overview**
- Installed repositories.
- Recent reviews.
- Review statistics.
- API usage.

**Repositories**
- Connected repositories.
- Review settings.
- Configuration status.

**Providers**
- Add API provider.
- Configure API keys.
- Select default model.
- Test provider connection.

**Review History**
- Previous reviews.
- Findings.
- Severity distribution.
- Review execution details.

**Settings**
- Account configuration.
- GitHub installation management.
- Default review preferences.

The dashboard should be minimal, professional, and engineering-oriented.

Avoid unnecessary visual complexity.

### 11. Operational Requirements

Implement:

- Background review processing.
- Webhook event deduplication.
- Idempotent job execution.
- Retry handling.
- API rate-limit awareness.
- Review execution timeouts.
- Structured logging.
- Health-check endpoints.

GitHub webhook processing should acknowledge valid events quickly and delegate lengthy work to background workers.

Prevent multiple workers from reviewing the same commit simultaneously.

### 12. Testing Requirements

Implement tests throughout development.

Required testing categories:

**Unit Testing**
- Review engine.
- Finding validation.
- Deduplication.
- Configuration parsing.
- Provider abstraction.

**Integration Testing**
- NVIDIA API integration using mocked responses.
- GitHub API integration.
- Webhook processing.
- Review submission.

**Security Testing**
- Invalid webhook signatures.
- Unauthorized repository access.
- Credential exposure.
- Malicious repository content.
- Prompt injection attempts.

**End-to-End Testing**
- Simulate a Pull Request.
- Trigger a review.
- Process model output.
- Publish inline comments.
- Verify the review summary.

Never depend on paid API calls for routine automated tests.

### 13. Development Roadmap

Implement the product incrementally.

#### Phase 1: Foundation
- Project structure.
- FastAPI application.
- Database integration.
- GitHub App authentication.
- Webhook verification.

Deliverable: A working GitHub App backend that can receive and authenticate Pull Request events.

#### Phase 2: AI Integration
- Provider abstraction.
- NVIDIA integration.
- Model configuration.
- Structured prompts.
- Response validation.

Deliverable: A working review engine that can analyse supplied code diffs.

#### Phase 3: GitHub Reviews
- Retrieve Pull Request diffs.
- Construct review context.
- Generate findings.
- Map findings to changed lines.
- Publish inline comments.
- Publish review summaries.

Deliverable: A complete automated GitHub code review workflow.

#### Phase 4: Reliability
- Background workers.
- Duplicate detection.
- Incremental reviews.
- Retry handling.
- Security hardening.

Deliverable: A stable application suitable for installation across multiple repositories.

#### Phase 5: Dashboard
- User authentication.
- Repository management.
- Provider configuration.
- Review history.
- Usage statistics.

Deliverable: A usable hosted ReviewBot platform.

#### Phase 6: Advanced Intelligence
- Cross-file analysis.
- Repository-level architectural context.
- Advanced review rules.
- Additional AI providers.
- Historical finding tracking.

Deliverable: A mature AI-powered code review platform.

### 14. Engineering Instructions for the AI Development Agent

These instructions are mandatory.

**Do not immediately start generating code.**

First:

1. Analyse the complete specification.
2. Identify architectural risks and missing requirements.
3. Propose a practical implementation architecture.
4. Identify dependencies and integration requirements.
5. Present a phased implementation plan.
6. Identify decisions requiring clarification.

Wait for explicit approval before beginning implementation.

Once implementation is approved:

- Work incrementally.
- Complete one phase at a time.
- Explain the purpose of each major component.
- Write maintainable, production-oriented code.
- Avoid unnecessary abstractions.
- Avoid overengineering.
- Do not generate placeholder implementations and claim they are complete.
- Do not silently omit requirements.
- Write tests alongside implementation.
- Run tests before declaring a phase complete.
- Document setup and configuration instructions.
- Maintain an updated implementation checklist.

If an architectural decision needs to change, explain why and obtain approval before making a significant deviation.

Never assume that an API integration works without testing it.

Never hardcode credentials, model identifiers, repository IDs, or environment-specific configuration.

### 15. MVP Acceptance Criteria

The MVP is considered complete only when:

1. A user can install ReviewBot on a GitHub repository.
2. A user can configure an NVIDIA API key.
3. A user can select an available NVIDIA model.
4. Opening a Pull Request triggers an automated review.
5. ReviewBot retrieves the actual changed code.
6. The AI identifies potential issues.
7. Findings are validated and normalised.
8. Relevant findings are published as inline comments.
9. An overall review summary is published.
10. Subsequent commits trigger incremental reviews.
11. Duplicate findings are suppressed.
12. Invalid configurations and API failures are handled gracefully.
13. API credentials are securely stored.
14. ReviewBot never modifies repository source code.
15. The application works across multiple independent repositories.

---

## Final Product Direction

ReviewBot should become a provider-independent AI code review platform with a GitHub-native experience.

Its initial differentiator is simple:

**Install it. Connect your AI provider. Let it review your code.**

The product should not compete with GitHub's existing repository management functionality. It should enhance the development workflow by providing intelligent, contextual, automated code reviews.
