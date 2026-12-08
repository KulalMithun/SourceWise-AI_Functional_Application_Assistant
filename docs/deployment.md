# Deployment, Backup, Restore, and Environment Reference

This guide describes local container startup, production deployment topology, backup and restore steps, and environment variables. It is written for operators and contributors.

## Local One-Command Start

```bash
python scripts/dev.py setup
python scripts/dev.py doctor
python scripts/dev.py up
```

Equivalent raw Docker Compose commands:

```bash
cp .env.example .env
docker compose up --build -d
docker compose logs -f
docker compose down
```

Services started (host ports configurable via `POSTGRES_PORT`, `REDIS_PORT`, `API_PORT`, `WEB_PORT` in `.env`):
- `postgres`: `pgvector/pgvector:pg16` on `${POSTGRES_PORT:-5432}` (named volume `pgdata`)
- `redis`: `redis:7-alpine` on `${REDIS_PORT:-6379}` (named volume `redis_data`)
- `migrate`: runs `alembic upgrade head && python -m app.db.seed`
- `api`: FastAPI on `${API_PORT:-8000}`
- `worker`: Arq async worker (`arq app.worker.WorkerSettings`)
- `web`: Next.js standalone server on `${WEB_PORT:-3000}`

## Cross-Platform Notes and Multi-Arch Images

- **Windows**: WSL2 with Docker Desktop is recommended; plain Docker Desktop on Windows 10/11 is also supported. Enable long Git paths once (`git config --global core.longpaths true`). `.gitattributes` enforces LF endings for scripts and Dockerfiles.
- **macOS (Intel & Apple Silicon) & ARM Linux**: Base images are pinned by multi-arch manifest digest (`linux/amd64` and `linux/arm64`). Build and publish multi-architecture images with:
  ```bash
  docker buildx build --platform linux/amd64,linux/arm64 -t sourcewise/api:0.1.0 ./apps/api
  docker buildx build --platform linux/amd64,linux/arm64 -t sourcewise/web:0.1.0 ./apps/web
  ```
- **CI Coverage**: Unit tests (`pytest tests/unit`) and frontend tests (`npm run test`) run on `ubuntu-latest`, `macos-latest`, and `windows-latest`. Full Docker Compose and Playwright browser E2E smoke tests run on `ubuntu-latest` because macOS and Windows GitHub-hosted runners do not provide nested Linux container support.
- **Bundled Fonts**: `DejaVuSans.ttf`, `DejaVuSans-Bold.ttf`, and `DejaVuSansMono.ttf` are bundled inside `apps/api/app/docs_gen/fonts/` so DOCX and PDF exports render identically on Linux (`WeasyPrint`) and Windows/macOS (`fpdf2`).

## Production Architecture (Managed Services)

- **Web (`apps/web`)**: Deploy to **Vercel** (root directory `apps/web`, set `NEXT_PUBLIC_API_BASE_URL=https://api.yourdomain.com/api/v1`).
- **API & Worker (`apps/api`)**: Deploy Docker containers to **Fly.io**, **Railway**, **Render**, or a VPS behind **Caddy** for automatic HTTPS.
- **PostgreSQL 16 + pgvector**: **Neon** or **Supabase** (ensure `CREATE EXTENSION vector` is enabled; Alembic migration `0001_initial_schema` executes this automatically).
- **Redis**: **Upstash** (or managed Redis with TLS `rediss://`).
- **Release step**: Always execute `alembic upgrade head` before rolling new `api`/`worker` containers.

### Production Startup Safety Checks

When `APP_ENV=production`, `Settings.validate_production_safety` refuses to boot if:
- `JWT_SECRET_KEY` or `TOKEN_ENCRYPTION_KEY` uses the development default
- `DEBUG=true`
- `COOKIE_SECURE=false`
- `CORS_ALLOWED_ORIGINS` includes `*`

## Backup & Restore

### PostgreSQL Backup
```bash
pg_dump --format=custom --no-owner --dbname="$DATABASE_URL" --file="sourcewise_$(date +%Y%m%d).dump"
```

### PostgreSQL Restore
```bash
pg_restore --clean --if-exists --no-owner --dbname="$DATABASE_URL" sourcewise_20261207.dump
```

Generated DOCX/PDF artifacts in `ARTIFACT_STORAGE_DIR` can be synced to object storage or backed up alongside the database volume (`artifacts`).

## Key Rotation

See [docs/security.md](security.md#credential-encryption--key-rotation-procedure) for zero-downtime `MultiFernet` key rotation using `TOKEN_ENCRYPTION_PREVIOUS_KEYS`.

## Environment Variable Reference

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `APP_ENV` | Yes | `development` | `development` \| `test` \| `staging` \| `production` |
| `DATABASE_URL` | Yes | `postgresql+asyncpg://...` | Async SQLAlchemy connection string |
| `REDIS_URL` | Yes | `redis://localhost:6379/0` | Redis URL for Arq + rate limiter + SSE |
| `JWT_SECRET_KEY` | Yes (prod) | dev placeholder | 32+ char HS256 signing secret |
| `TOKEN_ENCRYPTION_KEY` | Yes (prod) | dev placeholder | Fernet key for `repo_credentials` |
| `TOKEN_ENCRYPTION_PREVIOUS_KEYS` | No | `""` | Comma-separated previous Fernet keys during rotation |
| `COOKIE_SECURE` | Yes (prod) | `false` | Must be `true` over HTTPS in production |
| `CORS_ALLOWED_ORIGINS` | Yes | `http://localhost:3000` | Comma-separated origin allow-list |
| `LLM_PROVIDER` | Yes | `anthropic` | `anthropic` \| `openai` \| `fake` |
| `ANTHROPIC_API_KEY` | Conditional | `""` | Required when `LLM_PROVIDER=anthropic` |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` | Conditional | `""` | OpenAI or self-hosted OpenAI-compatible server |
| `EMBEDDING_PROVIDER` | Yes | `openai` | `openai` \| `voyage` \| `fake` |
| `ALLOWED_GIT_HOSTS` | Yes | `github.com,gitlab.com` | Comma-separated SSRF host allow-list |
| `GLOBAL_DAILY_LLM_BUDGET_USD` | No | `25.00` | Hard daily global LLM spend cap |
| `PROJECT_MONTHLY_LLM_BUDGET_USD` | No | `10.00` | Hard monthly per-project LLM spend cap |
| `ALLOW_DEMO_ACCOUNTS` | Yes (prod `false`) | `false` | Enables seeding and login for the 4 built-in starter/demo accounts (must stay `false` in production) |
| `DEMO_MODE` | No | `false` | Enables read-only demo banner/guidance when `ALLOW_DEMO_ACCOUNTS=true` |
