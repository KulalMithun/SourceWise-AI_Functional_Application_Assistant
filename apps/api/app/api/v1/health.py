"""Liveness and readiness probe endpoints."""

import importlib.metadata
import os
import shutil
import subprocess
from datetime import UTC, datetime
from functools import lru_cache

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1.schemas import HealthResponse, VersionResponse
from app.db.session import get_session_factory

router = APIRouter(tags=["Health"])
_PROCESS_START_DATE = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@lru_cache(maxsize=1)
def _resolve_app_version() -> str:
    try:
        return importlib.metadata.version("sourcewise-api")
    except importlib.metadata.PackageNotFoundError:
        return "0.1.0"


@lru_cache(maxsize=1)
def _resolve_git_commit() -> str:
    env_sha = os.environ.get("APP_GIT_COMMIT") or os.environ.get("GIT_COMMIT")
    if env_sha:
        return env_sha.strip()[:12]
    git_bin = shutil.which("git")
    if not git_bin:
        return "unknown"
    try:
        res = subprocess.run(  # noqa: S603
            [git_bin, "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=2,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()[:12]
    except Exception:
        return "unknown"
    return "unknown"


@router.get("/healthz", response_model=HealthResponse)
async def healthz() -> HealthResponse:
    """Liveness probe verifying the FastAPI process responds."""
    return HealthResponse(status="ok", checks={"process": "ok"})


@router.get("/readyz", response_model=HealthResponse)
async def readyz(request: Request) -> JSONResponse:
    """Readiness probe verifying PostgreSQL connectivity, Alembic version table, and Redis."""
    checks: dict[str, str] = {}
    healthy = True

    factory = get_session_factory()
    async with factory() as db:
        try:
            await db.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception:
            checks["database"] = "unavailable"
            healthy = False

        if checks.get("database") == "ok" and db.bind and db.bind.dialect.name == "postgresql":
            try:
                ver = (
                    await db.execute(text("SELECT version_num FROM alembic_version LIMIT 1"))
                ).scalar_one_or_none()
                checks["migrations"] = "ok" if ver else "pending"
                if not ver:
                    healthy = False
            except Exception:
                checks["migrations"] = "pending"
                healthy = False
        elif checks.get("database") == "ok":
            checks["migrations"] = "ok"
        await db.rollback()
        await db.close()

    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is not None:
        try:
            await redis_client.ping()
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "unavailable"
            healthy = False
    else:
        checks["redis"] = "not_configured"

    payload = HealthResponse(status="ok" if healthy else "degraded", checks=checks)
    return JSONResponse(status_code=200 if healthy else 503, content=payload.model_dump())


@router.get("/version", response_model=VersionResponse)
async def get_version() -> VersionResponse:
    """Return non-sensitive application version, commit SHA, build date, and schema revision."""
    schema_revision: str | None = None
    factory = get_session_factory()
    async with factory() as db:
        try:
            ver = (
                await db.execute(text("SELECT version_num FROM alembic_version LIMIT 1"))
            ).scalar_one_or_none()
            if ver is not None:
                schema_revision = str(ver)
        except Exception:
            schema_revision = None
        finally:
            await db.rollback()
            await db.close()

    return VersionResponse(
        app_version=_resolve_app_version(),
        git_commit=_resolve_git_commit(),
        build_date=os.environ.get("APP_BUILD_DATE", _PROCESS_START_DATE),
        schema_revision=schema_revision,
    )
