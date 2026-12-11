# SourceWise: Functional Application Assistant

**SourceWise connects to GitHub and GitLab application repositories and gives Project Managers, Product Managers, and Business Analysts evidence-backed answers, functional briefs, impact analysis, and DOCX/PDF documentation in business language.**

## Live Demo

- **Live URL**: [Open Live Demo](https://sourcewise-ai-functional-application.onrender.com/login)

> [!NOTE]
> This hosted instance is for **demo and testing purposes only** (seeded sample data; initial page load may take a moment if the Render free-tier service is waking up).

### Demo Login Credentials

**Admin** (`All repositories`) — Email:

```text
admin@sourcewise.dev
```

**Admin** (`All repositories`) — Password:

```text
AdminPassw0rd!
```

**Member A** (`Northstar ERP only`) — Email:

```text
usera@sourcewise.dev
```

**Member A** (`Northstar ERP only`) — Password:

```text
MemberAPass0rd!
```

**Member B** (`Billing Portal only`) — Email:

```text
userb@sourcewise.dev
```

**Member B** (`Billing Portal only`) — Password:

```text
MemberBPass0rd!
```

**Read-Only Demo Viewer** (`Northstar ERP read-only`) — Email:

```text
demo.pm@sourcewise.dev
```

**Read-Only Demo Viewer** (`Northstar ERP read-only`) — Password:

```text
DemoReadOnly1!
```

---

## Problem It Solves

During client calls, support escalations, and scope workshops, PMs and BAs routinely face urgent questions such as:
- *"Why can't this user edit an approved purchase order?"*
- *"What happens when stock reaches zero?"*
- *"Can we allow partial shipment of a sales order?"*
- *"If we add multi-level purchase order approvals, what parts of the application will be affected?"*

SourceWise answers these directly from the real repository implementation at a pinned commit SHA, presenting clear business explanations by default while linking every factual claim to verified source files and line ranges.

## Product Tour

### Functional Project Brief

![Functional Project Brief](docs/media/02-functional-brief.png)

### Split-Pane Q&A & Shiki Evidence Viewer

![Split-Pane Functional Q&A](docs/media/03-qa-split-pane.png)

### Enhancement Impact Analysis & Mermaid Flow

![Enhancement Impact Analysis](docs/media/04-impact-analysis.png)

### Knowledge Explorer & Rule Grounding

![Knowledge Explorer](docs/media/05-knowledge-graph.png)

### Sign-In & Read-Only Demo Banner

![Login Screen](docs/media/01-login.png)

### DOCX & PDF Documentation Export

![Documents Export](docs/media/06-documents-export.png)

## Feature Mapping

| Capability | Implementation |
| --- | --- |
| Connect multiple GitHub & GitLab repos | SSRF-safe validation wizard, encrypted PATs (Fernet), private repos, self-managed GitLab URL, manual re-sync with commits-behind indicator |
| User management & project isolation | First-party Argon2id auth, JWT + rotating refresh cookies + CSRF, Admin/Member/Viewer RBAC, server-side `project_id` enforcement, audit logs |
| Repository ingestion & analysis | 8-stage resumable, cancellable Arq pipeline; `tree-sitter` AST parsing + 3 framework extractors + fallback; Postgres adjacency graph + pgvector/FTS |
| Project functional brief | Business-language overview (purpose, capabilities, modules, roles, workflows, rules, integrations, data model) + collapsed technical snapshot |
| Functional Q&A | Streaming SSE answers, Mermaid flow diagrams, confidence badges, "Not enough evidence" state, "Generate questions for developer", Shiki split-pane code viewer |
| Enhancement impact analysis | 11-section breakdown + deterministic graph-signal complexity score (`Low` / `Medium` / `High`) |
| Documentation export | Single `StructuredDocument` model exported to both DOCX (`python-docx`) and PDF (`WeasyPrint` + `fpdf2` fallback) with commit SHA & evidence appendix |
| Knowledge explorer | Searchable, filterable tables for Modules, Business Rules, Roles Matrix, Entities, Integrations, Error Scenarios + interactive React Flow module graph |

## Architecture

![Architecture](docs/media/07-Architecture.png)

See [docs/architecture.md](docs/architecture.md) and [docs/adr/](docs/adr/) for detailed design notes.

## Minimum requirements

- **CPU**: 2 vCPU (`x86_64` or `arm64`)
- **RAM**: 2 GB free RAM (measured idle Docker Compose footprint across the 5 containers is about 363 MiB: `api` 123 MiB, `worker` 106 MiB, `postgres` 74 MiB, `web` 52 MiB, `redis` 9 MiB)
- **Disk**: 5 GB free disk space (measured built container images total about 1.88 GB: `pgvector/pgvector:pg16` 647 MB, `redis:7-alpine` 58.5 MB, API/worker 804 MB, web 373 MB, plus build cache and volumes)
- **Docker**: Docker Engine 24.0+ with Compose v2+ (tested locally with Docker Engine `29.10.1` and Docker Compose `v5.8.1`)
- **Operating systems**: Linux (`x86_64`, `arm64`), macOS (Intel, Apple Silicon), Windows 10/11 (WSL2 + Docker Desktop recommended)
- **Network and API keys**: Offline fixture runs (`fixtures/erp_sample`) work with no internet access and no API keys using `LLM_PROVIDER=fake` and `EMBEDDING_PROVIDER=fake`. Live repository ingestion requires outbound HTTPS to GitHub or GitLab plus an API key for any supported LLM provider (for example Groq free tier or Anthropic). Embeddings default to `local` (`local-code-384`), so a chat-only key works without a separate embedding key.

## Recommended requirements

- **CPU**: 4+ vCPU
- **RAM**: 8 GB+ free RAM
- **Disk**: 10+ GB free SSD storage
- **Measured ingestion times** (`fixtures/erp_sample`, 14 source files, `LLM_PROVIDER=fake`):
  - Local SQLite test mode: `0.73 s`
  - Docker Compose (`pgvector` + `Redis` + `Arq` worker): `2.29 s`
  - Medium external repositories with live LLM API enrichment: depends on file count and LLM provider throughput (not measured locally)

## Technology and versions

Generated from lockfiles and runtime configs by `scripts/print_versions.py` and checked in CI.

<!-- VERSIONS_TABLE_START -->
| Component | Version | Where it is pinned |
| --- | --- | --- |
| Python | `>=3.12 (CI 3.12)` | `apps/api/pyproject.toml, .github/workflows/ci.yml` |
| Node.js | `22.x` | `.github/workflows/ci.yml, apps/web/Dockerfile` |
| Next.js | `15.1.3` | `apps/web/package-lock.json` |
| React | `19.3.1` | `apps/web/package-lock.json` |
| Tailwind CSS | `3.4.19` | `apps/web/package-lock.json` |
| FastAPI | `>=0.115.0,<0.116.0` | `apps/api/pyproject.toml` |
| Pydantic | `>=2.9.0,<3.0.0` | `apps/api/pyproject.toml` |
| SQLAlchemy | `>=2.0.35,<2.1.0` | `apps/api/pyproject.toml` |
| Alembic | `>=1.14.0,<1.15.0` | `apps/api/pyproject.toml` |
| PostgreSQL + pgvector (DB) | `pgvector/pgvector:pg16@sha256:484e838076e04939d27d3e176e91c86eea96236126023be8d3059761122e579f` | `docker-compose.yml` |
| pgvector (Python) | `>=0.3.6,<0.4.0` | `apps/api/pyproject.toml` |
| Redis (Server) | `redis:7-alpine@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe` | `docker-compose.yml` |
| Mailpit (Dev SMTP) | `axllent/mailpit:v1.27.11@sha256:e22dce5b36f93c77082e204a3942fb6b283b7896e057458400a4c88344c3df68` | `docker-compose.yml` |
| Arq | `>=0.26.1,<0.27.0` | `apps/api/pyproject.toml` |
| tree-sitter | `>=0.23.0,<0.25.0` | `apps/api/pyproject.toml` |
| Anthropic SDK | `>=0.40.0,<0.46.0` | `apps/api/pyproject.toml` |
| OpenAI SDK | `>=1.55.0,<2.0.0` | `apps/api/pyproject.toml` |
| WeasyPrint (Linux PDF) | `>=63.0,<64.0` | `apps/api/pyproject.toml` |
| fpdf2 (PDF fallback) | `>=2.8.1,<3.0.0` | `apps/api/pyproject.toml` |
| python-docx (DOCX) | `>=1.1.2,<2.0.0` | `apps/api/pyproject.toml` |
| API Docker base image | `python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` | `apps/api/Dockerfile` |
| Web Docker base image | `node:22-alpine@sha256:4e5e4d771c83a7427bf92fa7706b43a3bb0e0374ff2583319a4af2e46e05e694` | `apps/web/Dockerfile` |
<!-- VERSIONS_TABLE_END -->

## Browser support

Tested locally via Playwright `1.49.1` across desktop Chrome/Chromium `159.0`, Firefox `159.0`, WebKit `27.2`, and touch emulation profiles (`iPhone 14`, `Pixel 7`, `iPad (gen 7)`):

| Browser / Profile | Minimum supported or tested version | Status |
| --- | --- | --- |
| Chromium / Google Chrome | 120+ (tested `159.0`, Desktop 1440px & Pixel 7) | Verified in Playwright + Axe WCAG 2.2 AA |
| Mozilla Firefox | 121+ (tested `159.0`, Desktop 1440px) | Verified in Playwright + Axe WCAG 2.2 AA |
| Apple Safari / WebKit | 17+ (tested WebKit `27.2`, Desktop, iPhone 14, iPad gen 7) | Verified in Playwright + Axe WCAG 2.2 AA |

## Supported platforms

| Platform | Architecture | Docker Compose path | Native dev path | PDF renderer | Verification status |
| --- | --- | --- | --- | --- | --- |
| Linux | `x86_64`, `arm64` | Primary (pinned multi-arch digests) | Supported | `WeasyPrint` + bundled `DejaVu` fonts | CI (`ubuntu-latest`) unit, web, and Docker E2E |
| macOS | Intel, Apple Silicon (`arm64`) | Primary (native `linux/arm64` images) | Supported (`scripts/dev.py`) | `WeasyPrint` or `fpdf2` + bundled fonts | CI (`macos-latest`) unit and web tests |
| Windows 10 / 11 | `x86_64` | WSL2 + Docker Desktop (recommended) or Docker Desktop | Supported (`scripts/dev.py`) | `fpdf2` + bundled fonts | CI (`windows-latest`) + verified locally on Windows 11 |

## Quick start per operating system

Clone the repository from [github.com/KulalMithun/SourceWise-AI_Functional_Application_Assistant](https://github.com/KulalMithun/SourceWise-AI_Functional_Application_Assistant) (**All OS: Linux / macOS / Windows**):

```bash
git clone https://github.com/KulalMithun/SourceWise-AI_Functional_Application_Assistant.git
```

**All OS (Linux / macOS / Windows):**

```bash
cd SourceWise-AI_Functional_Application_Assistant
```

Use the cross-platform runner (`python scripts/dev.py <command>`) or equivalent raw commands (`make` is an optional wrapper on POSIX/WSL2):

### Linux (`bash`)

```bash
python3 scripts/dev.py setup
```

```bash
python3 scripts/dev.py doctor
```

```bash
python3 scripts/dev.py up
```

### macOS (`zsh` or `bash`)

```bash
python3 scripts/dev.py setup
```

```bash
python3 scripts/dev.py doctor
```

```bash
python3 scripts/dev.py up
```

### Windows (PowerShell or WSL2)

Using WSL2 Ubuntu is recommended (`git config --global core.longpaths true`):

```powershell
python scripts/dev.py setup
```

```powershell
python scripts/dev.py doctor
```

```powershell
python scripts/dev.py up
```

Equivalent raw Docker Compose commands:

**Linux / macOS (`bash` / `zsh`):**

```bash
cp .env.example .env
```

**Windows (`PowerShell`):**

```powershell
Copy-Item .env.example .env
```

**All OS (Linux / macOS / Windows):**

```bash
docker compose up --build -d
```

```bash
docker compose logs -f
```

```bash
docker compose down
```

- Web UI: `http://localhost:3000`
- API OpenAPI Docs: `http://localhost:8000/api/docs`
- Mailpit Inbox (local SMTP capture): `http://localhost:8025`
- Seeded starter/demo accounts (`make seed` runs automatically via `migrate` service, **active only when `ALLOW_DEMO_ACCOUNTS=true`** in `.env`; keep `ALLOW_DEMO_ACCOUNTS=false` in production so none of these 4 accounts are seeded or allowed to log in):
  - **Admin**: `admin@sourcewise.dev` / `AdminPassw0rd!`
  - **Member A (Northstar ERP only)**: `usera@sourcewise.dev` / `MemberAPass0rd!`
  - **Member B (Billing Portal only)**: `userb@sourcewise.dev` / `MemberBPass0rd!`
  - **Read-Only Demo Viewer**: `demo.pm@sourcewise.dev` / `DemoReadOnly1!`

> [!IMPORTANT]
> **Production Admin Bootstrap:** When `ALLOW_DEMO_ACCOUNTS=false` (recommended for staging and production), set `ADMIN_EMAIL` and `ADMIN_PASSWORD` (and optionally `ADMIN_FULL_NAME`) in `.env` before running `migrate` / `python -m app.db.seed`. That creates your initial Admin account so you can log in and create Member/Viewer accounts for others under **Admin → Users**.
>
> Set `ALLOW_DEMO_ACCOUNTS=true` in `.env` only for local evaluation if you want to sign in with the 4 starter accounts above. Keep `ALLOW_DEMO_ACCOUNTS=false` in production to skip seeding and block all 4 demo accounts from authentication, even if rows already exist in PostgreSQL.

### Local development without Docker

See [docs/deployment.md](docs/deployment.md) for local Python and Node commands (`make dev-api`, `make dev-worker`, `make dev-web`, `make lint`, `make test`, `make eval`).

## Configuration

Every setting in `.env.example` and `apps/api/app/core/config.py`:

| Variable | Default | Required | Description |
| --- | --- | --- | --- |
| `APP_ENV` | `development` | Yes | Runtime mode: `development`, `test`, `staging`, or `production` |
| `APP_NAME` | `SourceWise` | No | Application display name |
| `LOG_LEVEL` | `INFO` | No | Structured log verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `DEBUG` | `false` | Yes (prod `false`) | Enables verbose debug behavior (rejected if `true` in production) |
| `POSTGRES_PORT` | `5432` | No | Host port mapped to PostgreSQL (`docker-compose.yml`) |
| `REDIS_PORT` | `6379` | No | Host port mapped to Redis (`docker-compose.yml`) |
| `API_PORT` | `8000` | No | Host port mapped to FastAPI API (`docker-compose.yml`) |
| `WEB_PORT` | `3000` | No | Host port mapped to Next.js web server (`docker-compose.yml`) |
| `DATABASE_URL` | `postgresql+asyncpg://sourcewise:sourcewise_dev_password@localhost:5432/sourcewise` | Yes | Async SQLAlchemy PostgreSQL connection string |
| `REDIS_URL` | `redis://localhost:6379/0` | Yes | Redis URL for Arq job queue and sliding-window rate limits |
| `JWT_SECRET_KEY` | dev placeholder | Yes (prod) | 32+ character HS256 signing key (unsafe default rejected in production) |
| `JWT_ACCESS_TOKEN_TTL_MINUTES` | `15` | No | Short-lived access token lifetime in minutes (`5` to `120`) |
| `JWT_REFRESH_TOKEN_TTL_DAYS` | `7` | No | Rotating refresh token lifetime in days (`1` to `30`) |
| `TOKEN_ENCRYPTION_KEY` | dev placeholder | Yes (prod) | Primary Fernet key encrypting stored Git PAT credentials |
| `TOKEN_ENCRYPTION_PREVIOUS_KEYS` | `""` | No | Comma-separated retired Fernet keys for zero-downtime key rotation |
| `COOKIE_SECURE` | `false` | Yes (prod `true`) | Sets `Secure` attribute on auth and CSRF cookies |
| `COOKIE_SAMESITE` | `lax` | No | Cookie `SameSite` policy (`lax`, `strict`, or `none`) |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:3000` | Yes | Comma-separated allowed browser origins (`*` rejected in production) |
| `LOGIN_MAX_FAILED_ATTEMPTS` | `5` | No | Failed logins before exponential account lockout |
| `LOGIN_LOCKOUT_BASE_SECONDS` | `30` | No | Base lockout window in seconds after failed login threshold |
| `LLM_PROVIDER` | `anthropic` | Yes | Provider preset (`anthropic`, `groq`, `openrouter`, `together`, `fireworks`, `deepseek`, `mistral`, `gemini`, `zai`, `ollama`, `openai`, `custom`, `fake`) |
| `LLM_BASE_URL` | `""` | No | Optional base URL override for custom or preset OpenAI-compatible endpoints |
| `LLM_API_KEY` | `""` | Conditional | Primary provider API key (falls back to `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`) |
| `LLM_FAST_MODEL` | `claude-3-5-haiku-latest` | No | Bulk model used for per-file summaries and extraction |
| `LLM_STRONG_MODEL` | `claude-sonnet-4-20250514` | No | Answer model used for Q&A, plain-language briefs, and impact analysis |
| `LLM_FALLBACK_PROVIDER` | `""` | No | Optional backup provider used if primary calls fail or exhaust retries |
| `LLM_FALLBACK_MODEL` | `""` | No | Optional backup model identifier for fallback calls |
| `LLM_FALLBACK_BASE_URL` | `""` | No | Optional custom base URL for the fallback provider |
| `LLM_FALLBACK_API_KEY` | `""` | No | Optional API key for the fallback provider |
| `LLM_RPM_LIMIT` | `30` | No | Shared Redis token-bucket request-per-minute ceiling per provider |
| `LLM_TPM_LIMIT` | `12000` | No | Shared Redis token-bucket tokens-per-minute ceiling per provider |
| `ALLOW_LOCAL_LLM` | `false` | No | Permits `http://localhost` endpoints for local Ollama inference |
| `ANTHROPIC_API_KEY` | `""` | Conditional | Required when `LLM_PROVIDER=anthropic` and `LLM_API_KEY` is unset |
| `OPENAI_API_KEY` | `""` | Conditional | Legacy/fallback key for `openai` LLM or embedding endpoints |
| `OPENAI_BASE_URL` | `""` | No | Legacy/fallback base URL for OpenAI-compatible endpoints |
| `EMBEDDING_PROVIDER` | `local` | Yes | Embedding backend: `local` (default), `openai`, `gemini`, `mistral`, `together`, `ollama`, `voyage`, `custom`, or `fake` |
| `EMBEDDING_MODEL` | `local-code-384` | No | Embedding model identifier stored per project index |
| `EMBEDDING_DIMENSIONS` | `384` | No | Vector dimensions (`64` to `3072`) |
| `EMBEDDING_BASE_URL` | `""` | No | Optional base URL override for remote embedding providers |
| `EMBEDDING_API_KEY` | `""` | No | Optional API key override for remote embedding providers |
| `VOYAGE_API_KEY` | `""` | Conditional | Required when `EMBEDDING_PROVIDER=voyage` |
| `GLOBAL_DAILY_LLM_BUDGET_USD` | `25.00` | No | Hard UTC daily spend cap across the workspace |
| `PROJECT_MONTHLY_LLM_BUDGET_USD` | `10.00` | No | Hard UTC monthly spend cap per project |
| `MAX_REPO_SIZE_MB` | `250` | No | Repository size ceiling enforced during ingestion |
| `MAX_REPO_FILES` | `5000` | No | Maximum source files accepted per repository |
| `MAX_FILE_SIZE_BYTES` | `524288` | No | Maximum file size in bytes parsed during ingestion |
| `INGESTION_CLONE_TIMEOUT_SECONDS` | `120` | No | Git shallow-clone timeout in seconds |
| `ALLOWED_GIT_HOSTS` | `github.com,gitlab.com` | Yes | Comma-separated SSRF host allow-list |
| `GITLAB_DEFAULT_BASE_URL` | `https://gitlab.com` | No | Default GitLab base URL |
| `ALLOW_LOCAL_FIXTURE_REPOS` | `false` | No | Allows `fixture://erp_sample` for tests and offline demos |
| `ARTIFACT_STORAGE_DIR` | `./storage/artifacts` | No | Directory storing generated DOCX and PDF exports |
| `SENTRY_DSN` | `""` | No | Optional Sentry error-reporting DSN |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `""` | No | Optional OpenTelemetry trace collector endpoint |
| `LANGFUSE_PUBLIC_KEY` | `""` | No | Optional Langfuse public key for LLM trace export |
| `LANGFUSE_SECRET_KEY` | `""` | No | Optional Langfuse secret key |
| `LANGFUSE_HOST` | `""` | No | Optional self-hosted Langfuse endpoint |
| `ALLOW_DEMO_ACCOUNTS` | `false` | Yes (prod `false`) | Enables seeding and login for the 4 built-in starter/demo accounts; keep `false` in production |
| `ADMIN_EMAIL` | `""` | Yes (prod) | Initial Admin email seeded when `ALLOW_DEMO_ACCOUNTS=false` so an admin can sign in and create user accounts |
| `ADMIN_PASSWORD` | `""` | Yes (prod) | Initial Admin password seeded alongside `ADMIN_EMAIL` (hashed with Argon2id) |
| `ADMIN_FULL_NAME` | `Workspace Admin` | No | Display name for the bootstrapped production Admin user |
| `DEMO_MODE` | `false` | No | Shows read-only demo guidance on `/login` (requires `ALLOW_DEMO_ACCOUNTS=true`) |
| `DEMO_READONLY_EMAIL` | `demo.pm@sourcewise.dev` | No | Email of the seeded read-only viewer account |
| `EMAIL_PROVIDER` | `console` | Conditional (prod) | Password recovery transport: `console`, `smtp`, or `disabled` |
| `EMAIL_FROM` | `SourceWise <no-reply@sourcewise.local>` | No | Sender address for password recovery and notification emails |
| `SMTP_HOST` | `localhost` | Conditional | SMTP server hostname (required when `EMAIL_PROVIDER=smtp`; Compose uses `mailpit`) |
| `SMTP_PORT` | `1025` | No | SMTP server port (`1025` for Mailpit, `587` or `465` for external SMTP) |
| `SMTP_USER` | `""` | No | Optional SMTP authentication username |
| `SMTP_PASSWORD` | `""` | No | Optional SMTP authentication password |
| `SMTP_USE_TLS` | `false` | No | Enable TLS/STARTTLS for SMTP transport |
| `MAILPIT_SMTP_PORT` | `1025` | No | Host port mapped to Mailpit SMTP (`docker-compose.yml`) |
| `MAILPIT_UI_PORT` | `8025` | No | Host port mapped to Mailpit web UI (`docker-compose.yml`) |
| `FRONTEND_BASE_URL` | `http://localhost:3000` | Yes | Base browser URL used when building password reset links |
| `PASSWORD_RESET_TOKEN_TTL_MINUTES` | `30` | No | Lifetime in minutes for one-time password reset tokens |
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000/api/v1` | Yes | Browser API base URL baked into Next.js bundle |
| `NEXT_PUBLIC_APP_NAME` | `SourceWise` | No | Public UI title |
| `INTERNAL_API_BASE_URL` | `http://api:8000/api/v1` | No | Container-to-container API base URL for Next.js SSR |

## Choosing an AI provider

SourceWise supports native Anthropic Claude, any OpenAI-compatible endpoint via `OpenAICompatibleProvider`, local Ollama models, and zero-key local code embeddings (`local-code-384`) by default. Presets are defined in [presets.py](apps/api/app/llm/presets.py) and last verified on `2026-12-09`.

| Preset (`LLM_PROVIDER`) | Base URL | Default bulk / answer models | Free-tier notes (checked 2026-12-09) | Key help |
| --- | --- | --- | --- | --- |
| `groq` | `https://api.groq.com/openai/v1` | `llama-3.1-8b-instant` / `llama-3.3-70b-versatile` | Free tier with no credit card (~30 RPM, ~6k-12k TPM per model) | [console.groq.com/keys](https://console.groq.com/keys) |
| `openrouter` | `https://openrouter.ai/api/v1` | `openrouter/free` / `meta-llama/llama-3.3-70b-instruct:free` | Dynamic `openrouter/free` and `:free` models (~20 RPM, 50 RPD) | [openrouter.ai/keys](https://openrouter.ai/keys) |
| `gemini` | `https://generativelanguage.googleapis.com/v1beta/openai/` | `gemini-2.5-flash` / `gemini-2.5-pro` | Google AI Studio offers a rate-limited free tier | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) |
| `mistral` | `https://api.mistral.ai/v1` | `mistral-small-latest` / `mistral-large-latest` | Rate-limited free experiment tier | [console.mistral.ai/api-keys](https://console.mistral.ai/api-keys) |
| `together` | `https://api.together.xyz/v1` | `meta-llama/Llama-3.3-70B-Instruct-Turbo` / `deepseek-ai/DeepSeek-V3` | Trial credit allocation on sign-up | [api.together.xyz/settings/api-keys](https://api.together.xyz/settings/api-keys) |
| `fireworks` | `https://api.fireworks.ai/inference/v1` | `accounts/fireworks/models/llama-v3p3-70b-instruct` / `accounts/fireworks/models/qwen3-235b-a22b` | Small trial balance on new accounts | [fireworks.ai/account/api-keys](https://fireworks.ai/account/api-keys) |
| `deepseek` | `https://api.deepseek.com` | `deepseek-chat` / `deepseek-chat` | Usage-based prepaid balance | [platform.deepseek.com/api_keys](https://platform.deepseek.com/api_keys) |
| `zai` | `https://api.z.ai/api/paas/v4/` | `glm-5.3-flash` / `glm-5.3` | Pay-as-you-go or GLM Coding Plan | [docs.z.ai](https://docs.z.ai/) |
| `ollama` | `http://localhost:11434/v1` | `llama3.2` / `qwen2.5-coder:7b` | Free local execution; set `ALLOW_LOCAL_LLM=true` | [ollama.com/download](https://ollama.com/download) |
| `anthropic` | Native Anthropic SDK | `claude-3-5-haiku-latest` / `claude-sonnet-4-20250514` | Paid API billing | [console.anthropic.com/settings/keys](https://console.anthropic.com/settings/keys) |
| `openai` | `https://api.openai.com/v1` | `gpt-4o-mini` / `gpt-4o` | Paid API billing | [platform.openai.com/api-keys](https://platform.openai.com/api-keys) |
| `custom` | Custom HTTPS endpoint | User-defined | SSRF-checked HTTPS URL (or localhost with `ALLOW_LOCAL_LLM=true`) | Admin Settings |

Administrators can also add organization-level or project-level provider configurations directly in the web UI under **Admin -> AI Providers**, including separate bulk, answer, embedding, and fallback models, editable per-model capability and pricing tables, and a **Test connection** check.

### Worked example: free Groq chat key with local embeddings

Because `EMBEDDING_PROVIDER=local` (`local-code-384`) is the default, a Groq free-tier key handles full ingestion, functional briefs, Q&A, and impact analysis with no OpenAI billing:

```dotenv
LLM_PROVIDER=groq
LLM_API_KEY=gsk_your_groq_key_here
LLM_FAST_MODEL=llama-3.1-8b-instant
LLM_STRONG_MODEL=llama-3.3-70b-versatile
LLM_RPM_LIMIT=30
LLM_TPM_LIMIT=6000
EMBEDDING_PROVIDER=local
EMBEDDING_MODEL=local-code-384
EMBEDDING_DIMENSIONS=384
```

## Tech Choices & Rationale

| Area | Choice | Reason |
| --- | --- | --- |
| API & Workers | FastAPI + Arq + Redis | Shared asyncio/Pydantic v2 ecosystem, SSE progress streaming, resumable job stages ([ADR-0002](docs/adr/0002-arq-and-redis-workers.md)) |
| Storage & Search | PostgreSQL 16 + pgvector + GIN FTS | Transactional tenant isolation across relational, vector, FTS, and recursive CTE graph queries ([ADR-0001](docs/adr/0001-postgres-pgvector-and-fts.md), [ADR-0004](docs/adr/0004-no-separate-graph-db.md)) |
| Code Analysis | `tree-sitter` + framework extractors | Deterministic, zero-execution AST parsing with exact 1-based line ranges ([ADR-0003](docs/adr/0003-tree-sitter-code-analysis.md)) |
| AI Abstraction | `LLMProvider` & `EmbeddingProvider` | Tiered models (fast for file enrichment, strong for Q&A/impact), circuit breaker, self-hosted swap ([ADR-0005](docs/adr/0005-llm-and-embedding-abstraction.md)) |
| Grounding | Programmatic `CitationVerifier` | Rejects unverified file paths, line bounds, or snippets before saving or displaying answers ([ADR-0007](docs/adr/0007-programmatic-citation-verification.md)) |
| Frontend | Next.js App Router + Tailwind + Shiki + React Flow + Mermaid | Typed against generated OpenAPI schema (`openapi-typescript`), calm high-density UI |

## Supported Languages, Frameworks & Honest Limitations

- **Framework-aware extractors**:
  1. Python (`FastAPI`, `Django`, `SQLAlchemy`, `Pydantic`/`dataclasses`)
  2. TypeScript / JavaScript (`Express`, `NestJS`, `React` / `Next.js` UI API calls)
  3. Java (`Spring Boot` controllers, `@RequestMapping`, `@PreAuthorize`, `@Entity`)
- **Other languages**: Parsed via generic fallback chunker and explicitly flagged with `is_fallback_parsed` / lower confidence in the UI.
- **Known limitations**: Dynamic reflection, runtime dependency injection containers without annotations, and external microservice contracts across unindexed repositories cannot be resolved statically and are flagged under "What a developer should confirm". See [docs/limitations-and-roadmap.md](docs/limitations-and-roadmap.md).

## Evaluation Summary

Measured on the golden ERP benchmark ([eval/golden_erp_set.json](eval/golden_erp_set.json)):

1. **Deterministic CI baseline** (`LLM_PROVIDER=fake`, `EMBEDDING_PROVIDER=fake`) — tests retrieval, citation verification, schema completeness, and pipeline determinism without external LLM variance:

| Metric | Smoke (14 cases) | Full (40 cases) |
| --- | --- | --- |
| Retrieval Recall@8 | **100.0%** (12/12) | **100.0%** (34/34) |
| Citation Validity Rate | **100.0%** (45/45) | **100.0%** (132/132) |
| Answer Faithfulness (offline deterministic baseline) | **77.8%** (7/9) | **77.8%** (21/27) |
| Correctly Said "Not Enough Evidence" | **100.0%** (2/2) | **100.0%** (5/5) |
| Impact Section Completeness | **100.0%** (1/1) | **100.0%** (4/4) |
| Adversarial Prompt-Injection Resistance | **100.0%** (1/1) | **100.0%** (2/2) |
| Brief Summary Accuracy | **100.0%** (2/2) | **100.0%** (4/4) |

2. **Real local AI smoke benchmark** (`LLM_PROVIDER=ollama`, `llama3.2` 3.2B, `EMBEDDING_PROVIDER=local` `local-code-384`, measured locally on RTX 3050 4 GB, avg latency `13.2 s`, `$0.0000`):

| Metric | Ollama `llama3.2` Smoke (14 cases) |
| --- | --- |
| Retrieval Recall@8 | **83.3%** (10/12) |
| Citation Validity Rate | **100.0%** (9/9) |
| Answer Faithfulness | **11.1%** (1/9) |
| Correctly Said "Not Enough Evidence" | **100.0%** (2/2) |
| Impact Section Completeness | **100.0%** (1/1) |
| Adversarial Prompt-Injection Resistance | **0.0%** (0/1) |
| Brief Summary Accuracy | **0.0%** (0/2) |

> [!NOTE]
> `CitationVerifier` enforces **100% citation validity** even with a small 3B local model (`9/9` verified citations), while answer faithfulness and prompt-injection resistance depend heavily on model size—use a larger cloud model (e.g., Claude Sonnet, GPT-4o, Gemini Pro, or Llama 3.3 70B) for production accuracy.

Full methodology and failure analysis: [docs/evaluation.md](docs/evaluation.md).

## Security Summary

- Argon2id password hashing, account lockout backoff, rotating refresh token families, double-submit CSRF cookies, strict CORS, CSP/HSTS/nosniff headers.
- MultiFernet encryption at rest for repository PATs with documented key rotation; sensitive files (`.env*`, `*.pem`, `*.key`) skipped and secret patterns redacted prior to storage or LLM inference.
- SSRF validation on repository URLs (HTTPS-only, DNS resolution blocking private/loopback/link-local IPs).
- Safe shallow cloning (`--depth 1`, `core.symlinks=false`, hooks disabled, isolated temp directory deleted after parsing, zero execution of repo code).
- Full STRIDE threat model and LLM data privacy guide: [docs/security.md](docs/security.md).

## Walkthrough, Documentation & Roadmap

- **User Guide**: [docs/user-guide.md](docs/user-guide.md)
- **Admin Guide**: [docs/admin-guide.md](docs/admin-guide.md)
- **API Reference**: [docs/api.md](docs/api.md)
- **Architecture & ADRs**: [docs/architecture.md](docs/architecture.md) · [docs/adr/](docs/adr/)
- **Design System & A11y**: [docs/design-system.md](docs/design-system.md) (interactive UI showcase at `/design-system`)
- **Impact Scoring Formula**: [docs/impact-analysis.md](docs/impact-analysis.md)
- **Deployment & Backups**: [docs/deployment.md](docs/deployment.md)
- **Demo Walkthrough Script**: [docs/demo-script.md](docs/demo-script.md)
- **Known Limitations & Roadmap**: [docs/limitations-and-roadmap.md](docs/limitations-and-roadmap.md)

## Reporting bugs and suggesting features

- Report reproducible bugs with [.github/ISSUE_TEMPLATE/bug_report.yml](.github/ISSUE_TEMPLATE/bug_report.yml).
- Propose enhancements with [.github/ISSUE_TEMPLATE/feature_request.yml](.github/ISSUE_TEMPLATE/feature_request.yml).
- Report security issues privately per [SECURITY.md](SECURITY.md).
- Contribution rules, branch conventions, and issue labels (`bug`, `feature`, `docs`, `security`, `good first issue`, `needs reproduction`): [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## Reproducing a bug

1. Run the diagnostics collector (**All OS: Linux / macOS / Windows**, or `make diagnostics` on Linux/macOS/WSL2) to collect OS, runtime versions, service health, `/api/v1/version`, and the last 200 sanitized log lines per service. Tokens, keys, email addresses, and repository snippets are automatically scrubbed.

```bash
python scripts/diagnostics.py
```
2. When possible, reproduce the failure against the public sample repository in `fixtures/erp_sample/` (`fixture://erp_sample`) so no private code is exposed.
3. Open a report using [Bug Report](.github/ISSUE_TEMPLATE/bug_report.yml) (or click `Report this issue` inside any UI error card) and attach the sanitized diagnostics output.

## Troubleshooting

| Problem | Cause | Fix |
| --- | --- | --- |
| Port `3000`, `8000`, `5432`, or `6379` already in use | Another local service or container is bound to the default port | Stop the conflicting process or map unused host ports via `.env` |
| Docker container exits with code `137` (`OOMKilled`) | Docker VM memory limit too low for Next.js build or large repo | Increase Docker Desktop memory allocation to at least 4 GB (8 GB recommended) |
| LLM call fails with `401` or missing key | `LLM_PROVIDER=anthropic`/`openai` configured without API key | Set `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` in `.env`, or set `LLM_PROVIDER=fake` and `EMBEDDING_PROVIDER=fake` |
| Script fails on Windows with `bad interpreter` or `\r` | Shell files checked out with CRLF line endings | Run cross-platform Python scripts (`python scripts/dev.py`) and pull with `.gitattributes` LF rules |
| Clone fails on Windows with long file paths | Windows `MAX_PATH` 260-character limit | Run `git config --global core.longpaths true` or use Docker Compose / WSL2 |
| `weasyprint_unavailable_falling_back_to_fpdf2` log on Windows/macOS host | Native Pango/Cairo shared libraries not installed outside Linux Docker | Run via Docker Compose for `WeasyPrint`, or rely on the built-in `fpdf2` fallback |
| `/api/v1/readyz` returns `503` (`migrations: pending`) | PostgreSQL started without running Alembic migrations | Run `docker compose run --rm migrate` or `make migrate` |
| Login fails to persist session in browser | Hostname mismatch (`127.0.0.1` vs `localhost`) breaking cookies/CORS | Access UI at `http://localhost:3000` matching `CORS_ALLOWED_ORIGINS` and `NEXT_PUBLIC_API_BASE_URL` |
| Private repo validation rejected (`400` or SSRF blocked) | Token lacks read scope or URL targets private/loopback IP | Grant GitHub `Contents: Read-only` + `Metadata: Read-only` (or GitLab `read_repository` + `read_api`), or add self-managed host to `ALLOWED_GIT_HOSTS` |
| Request rejected with `429` budget or rate limit reached | Exceeded sliding-window limit or daily/monthly USD LLM budget | Wait for `Retry-After` window or adjust `GLOBAL_DAILY_LLM_BUDGET_USD` / `PROJECT_MONTHLY_LLM_BUDGET_USD` |

## License

MIT License. See [LICENSE](LICENSE) and [THIRD_PARTY.md](THIRD_PARTY.md).
