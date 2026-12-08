# Contributing to SourceWise

This guide explains how to set up a local development environment, run tests and evaluations, and submit changes. It is written for contributors and reviewers.

## Development Setup

1. Copy `.env.example` to `.env`. For offline work without paid API keys, set `LLM_PROVIDER=fake` and `EMBEDDING_PROVIDER=fake`.
2. Verify prerequisites by running `python scripts/dev.py doctor`.
3. Start services with `python scripts/dev.py up` (or `docker compose up --build`), or run backend and frontend locally using `python scripts/dev.py setup` and the commands in `docs/deployment.md`.
4. Install pre-commit hooks with `pre-commit install`.

## Branch and Commit Conventions

Create feature or fix branches from `main` using descriptive names such as `fix/eval-recall-tokenizer` or `feat/bug-report-diagnostics`.

Write commit messages using Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`, `ci:`). Keep each commit focused on one concern and verify that lint and tests pass before committing.

## Running Tests and Checks

- Cross-platform runner: `python scripts/dev.py lint` and `python scripts/dev.py test`.
- Style check: `python scripts/check_style.py`.
- Backend directly (`apps/api`): `ruff check .`, `ruff format --check .`, `mypy app`, and `pytest -v`.
- Frontend directly (`apps/web`): `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run test`, and `npm run build`.
- End-to-end tests (`apps/web`): `npm run test:e2e`.

## Running the Evaluation Suite

Run the smoke evaluation (12 cases) or the full golden ERP benchmark (36 cases):

```bash
python scripts/dev.py eval
python scripts/dev.py eval --mode full
```

When reporting evaluation numbers, record whether `LLM_PROVIDER=fake` or a live LLM provider was used. See `docs/evaluation.md` for details.

## Proposing a Change

1. Check open issues or file a feature request using `.github/ISSUE_TEMPLATE/feature_request.yml`.
2. Add tests covering new logic and ensure architectural boundaries (`api -> services -> domain/db`) and server-side `project_id` authorization checks are preserved.
3. Record significant architectural decisions in `docs/adr/`.
4. Open a pull request filling out `.github/pull_request_template.md` and link the relevant issue.

## Issue Labels

- `bug`: Confirmed defect in application behavior or packaging.
- `feature`: Proposed functional or technical enhancement.
- `docs`: Documentation, README, ADR, or runbook improvement.
- `security`: Vulnerability or hardening item (public issues must not contain exploit details or secrets).
- `good first issue`: Scoped task suitable for a first-time contributor.
- `needs reproduction`: Bug report waiting for diagnostics output or steps using `fixtures/erp_sample`.
