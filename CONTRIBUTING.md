# Contributing to SourceWise

## Development Setup

1. Copy `.env.example` to `.env` and fill in provider keys (or use `LLM_PROVIDER=fake` and `EMBEDDING_PROVIDER=fake` for offline testing).
2. Start backing services and app via `docker compose up --build`, or run backend/frontend locally using `Makefile` targets.
3. Install pre-commit hooks: `pre-commit install`.

## Code Quality Standards

- **Backend**: `ruff check`, `ruff format --check`, `mypy` (strict on core modules), and `pytest`.
- **Frontend**: `eslint`, `prettier --check`, `tsc --noEmit`, `vitest`, and Playwright e2e.
- **Commits**: Follow [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`, `ci:`).
- **Architecture**: Respect module boundaries (`api -> services -> repositories/domain`). Do not introduce circular imports or bypass tenant (`project_id`) authorization checks.
- **Documentation**: Any architectural choice or requirement ambiguity resolution requires an ADR under `docs/adr/`.
