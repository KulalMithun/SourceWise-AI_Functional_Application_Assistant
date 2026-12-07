"""Liveness and readiness probe endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.api.v1.schemas import HealthResponse

router = APIRouter(tags=["Health"])


@router.get("/healthz", response_model=HealthResponse)
async def healthz() -> HealthResponse:
    """Liveness probe verifying the FastAPI process responds."""
    return HealthResponse(status="ok", checks={"process": "ok"})


@router.get("/readyz", response_model=HealthResponse)
async def readyz(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JSONResponse:
    """Readiness probe verifying PostgreSQL connectivity, Alembic version table, and Redis."""
    checks: dict[str, str] = {}
    healthy = True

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
