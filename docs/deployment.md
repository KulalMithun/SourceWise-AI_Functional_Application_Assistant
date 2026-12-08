# Deployment, Backup, Restore, and Environment Reference

This guide describes local container startup, production deployment topology, backup and restore steps, and environment variables. It is written for operators and contributors.

## Local One-Command Start

```bash
cp .env.example .env
docker compose up --build
```

Services started:
- `postgres`: `pgvector/pgvector:pg16` on port `5432`
- `redis`: `redis:7-alpine` on port `6379`
- `migrate`: runs `alembic upgrade head && python -m app.db.seed`
- `api`: FastAPI on port `8000`
- `worker`: Arq async worker (`arq app.worker.WorkerSettings`)
- `web`: Next.js standalone server on port `3000`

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
| `DEMO_MODE` | No | `false` | Enables read-only demo banner/guidance |
