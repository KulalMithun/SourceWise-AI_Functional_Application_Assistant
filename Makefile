.PHONY: setup dev up down logs dev-api dev-worker dev-web migrate seed lint test eval eval-full diagnostics doctor build clean

setup:
	python scripts/dev.py setup

dev:
	python scripts/dev.py up

up:
	python scripts/dev.py up

down:
	python scripts/dev.py down

logs:
	python scripts/dev.py logs

dev-api:
	cd apps/api && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-worker:
	cd apps/api && arq app.worker.WorkerSettings

dev-web:
	cd apps/web && npm run dev

migrate:
	python scripts/dev.py migrate

seed:
	python scripts/dev.py seed

lint:
	python scripts/dev.py lint

test:
	python scripts/dev.py test

eval:
	python scripts/dev.py eval --mode smoke

eval-full:
	python scripts/dev.py eval --mode full

diagnostics:
	python scripts/dev.py diagnostics

doctor:
	python scripts/dev.py doctor

build:
	cd apps/web && npm run build

clean:
	python -c "import pathlib, shutil; [shutil.rmtree(p, ignore_errors=True) for name in ('__pycache__', '.pytest_cache') for p in pathlib.Path('.').rglob(name)]"
