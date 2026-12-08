# REST and SSE API Reference (`/api/v1`)

This reference summarizes the REST and SSE API surface, error format, and typed client generation workflow. It is written for backend and frontend developers.

All endpoints are versioned under `/api/v1`, emit `X-Request-ID` headers, and return RFC 7807 `application/problem+json` errors on failure.

Interactive OpenAPI documentation (in non-production environments) is served at `/api/docs` and `/api/openapi.json`.

## Generating the Typed Frontend Client

Whenever backend request/response schemas change:

```bash
cd apps/api
python -c "import json; from pathlib import Path; from app.main import create_app; from app.core.config import Settings; app = create_app(Settings(app_env='test')); Path('../web/openapi.json').write_text(json.dumps(app.openapi(), indent=2))"
cd ../web
npm run generate:api
```

## Endpoint Groups

- **Health**: `GET /api/v1/healthz`, `GET /api/v1/readyz`
- **Authentication**: `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `POST /auth/logout-all`, `GET /auth/me`, `GET /auth/sessions`, `POST /auth/change-password`
- **Projects**: `POST /projects/validate`, `GET /projects`, `POST /projects`, `GET /projects/{id}`, `POST /projects/{id}/resync`, `DELETE /projects/{id}`
- **Ingestion & Source Files**: `GET /projects/{id}/ingestions`, `GET /projects/{id}/ingestions/{run_id}`, `POST /projects/{id}/ingestions/{run_id}/cancel`, `POST /projects/{id}/ingestions/{run_id}/retry`, `GET /projects/{id}/ingestions/{run_id}/events` (SSE), `GET /projects/{id}/files/content`
- **Brief & Knowledge Explorer**: `GET /projects/{id}/brief`, `GET /projects/{id}/knowledge`, `GET /projects/{id}/graph`
- **Functional Q&A**: `GET/POST /projects/{id}/conversations`, `GET /projects/{id}/conversations/{cid}/messages`, `POST /projects/{id}/conversations/{cid}/ask`, `POST /projects/{id}/conversations/{cid}/ask/stream` (SSE), `POST /projects/{id}/messages/{mid}/dev-questions`, `POST /projects/{id}/messages/{mid}/feedback`, `POST /projects/{id}/conversations/{cid}/share`
- **Impact Analysis**: `POST /projects/{id}/impact-analysis`
- **Documentation Export**: `GET/POST /projects/{id}/documents`, `GET /projects/{id}/documents/{doc_id}/download?format=docx|pdf`
- **Admin**: `GET/POST /admin/users`, `PATCH /admin/users/{uid}`, `POST /admin/users/{uid}/reset-password`, `GET/POST/DELETE /admin/projects/{pid}/members`, `GET /admin/audit-logs`, `GET /admin/ingestion-runs`, `GET /admin/usage`

## Cookie & CSRF Convention

Browser requests authenticate with `httpOnly` `sw_access_token` and `sw_refresh_token` cookies. Every `POST`, `PUT`, `PATCH`, or `DELETE` call (except `/auth/login`) must include the `X-CSRF-Token` header matching the `sw_csrf_token` cookie.
