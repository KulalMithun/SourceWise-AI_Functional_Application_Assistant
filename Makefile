.PHONY: dev dev-api dev-worker dev-web migrate seed lint test eval eval-full diagnostics build clean

dev:
	docker compose up --build

dev-api:
	cd apps/api && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-worker:
	cd apps/api && arq app.worker.WorkerSettings

dev-web:
	cd apps/web && npm run dev

migrate:
	cd apps/api && alembic upgrade head

seed:
	cd apps/api && python -m app.db.seed

lint:
	cd apps/api && ruff check . && ruff format --check . && mypy app
	cd apps/web && npm run lint && npm run typecheck

test:
	cd apps/api && pytest
	cd apps/web && npm run test

eval:
	cd apps/api && PYTHONPATH=../.. python -m eval.run_eval --mode smoke

eval-full:
	cd apps/api && PYTHONPATH=../.. python -m eval.run_eval --mode full

diagnostics:
	python scripts/diagnostics.py

build:
	cd apps/web && npm run build

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
