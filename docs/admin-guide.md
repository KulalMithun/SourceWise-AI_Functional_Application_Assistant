# Administrator Guide

This guide covers role definitions, user management, project access mapping, usage monitoring, and audit logs. It is written for workspace administrators.

## Roles

- **Admin**: Full access to user management, project access mapping, audit logs, ingestion monitoring, LLM usage/cost dashboards, and all organization projects.
- **Member**: Access only to assigned projects (`project_members`); can connect repositories (unless restricted by team policy), re-sync assigned projects, ask Q&A, run impact analysis, and generate/download documents.
- **Viewer**: Read-only access to assigned projects; cannot create/delete/re-sync projects, generate documents, or change demo viewer password.

## Managing Users & Project Access Mapping

1. Navigate to **Admin & Access** (`/admin`).
2. Create users with role `member`, `viewer`, or `admin` (passwords require 10+ characters, mixed case, and at least one digit or symbol).
3. Under **Project Access Mapping**, choose a project and grant or revoke individual users. Server-side authorization enforces membership on every `/api/v1/projects/{project_id}/*` endpoint.
4. Deactivating a user immediately revokes all active refresh/access sessions.

## Audit Logs & Usage Tracking

- **Security & Functional Audit Log**: Inspect `auth.login_succeeded`, `auth.login_failed`, `auth.logout_all`, `project.connected`, `project.deleted`, `admin.project_access_granted`, `qa.question_asked`, `impact.analyzed`, and `document.downloaded`.
- **LLM Usage & Spend Caps**: View total calls, input/output tokens, prompt cache hits, and estimated USD cost per project. Configure hard daily global (`GLOBAL_DAILY_LLM_BUDGET_USD`) and monthly per-project (`PROJECT_MONTHLY_LLM_BUDGET_USD`) limits via environment variables.

## Data Retention & Project Deletion

Deleting a project (`DELETE /api/v1/projects/{project_id}`) cascades across PostgreSQL (`source_files`, `symbols`, `graph_edges`, `chunks`, `knowledge_items`, `conversations`, `messages`, `generated_documents`, `repo_credentials`) and deletes generated `.docx`/`.pdf` artifact files from `ARTIFACT_STORAGE_DIR`.
