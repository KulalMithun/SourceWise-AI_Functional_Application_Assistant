"""Concurrency and load sanity checks for health, rate limiter, and Q&A endpoints."""

import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from app.core.config import Settings
from app.core.csrf import CSRF_HEADER_NAME
from app.core.rate_limit import RateLimiter
from app.core.security import hash_password
from app.db import models  # noqa: F401
from app.db.base import Base
from app.db.models import IngestionRun, Organization, Project, ProjectMember, User
from app.db.session import get_db_session
from app.ingestion.pipeline import run_ingestion_pipeline
from app.main import create_app
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


@pytest.fixture
async def load_client(
    test_settings: Settings, tmp_path: Path
) -> AsyncGenerator[tuple[AsyncClient, Project], None]:
    test_settings.artifact_storage_dir = str(tmp_path / "load_artifacts")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as session:
            yield session

    async with factory() as seed_db:
        org = Organization(name="Load Org", slug="load-org")
        seed_db.add(org)
        await seed_db.flush()
        admin = User(
            organization_id=org.id,
            email="load-admin@example.com",
            full_name="Load Admin",
            password_hash=hash_password("LoadAdmin123!"),
            role="admin",
        )
        seed_db.add(admin)
        await seed_db.flush()
        project = Project(
            organization_id=org.id,
            name="Load ERP",
            slug="load-erp",
            provider="github",
            repo_url="fixture://erp_sample",
            default_branch="main",
            status="queued",
        )
        seed_db.add(project)
        await seed_db.flush()
        seed_db.add(ProjectMember(project_id=project.id, user_id=admin.id))
        run = IngestionRun(
            project_id=project.id,
            trigger_user_id=admin.id,
            branch="main",
            status="queued",
        )
        seed_db.add(run)
        await seed_db.commit()
        await run_ingestion_pipeline(seed_db, run_id=run.id, settings=test_settings)
        await seed_db.refresh(project)

    app = create_app(test_settings)
    app.state.rate_limiter = RateLimiter()
    app.dependency_overrides[get_db_session] = override_get_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, project

    await engine.dispose()


async def test_concurrent_health_and_rate_limit_burst(
    load_client: tuple[AsyncClient, Project],
) -> None:
    """Verify burst health checks succeed and auth/brief reads stay healthy under concurrency."""
    client, project = load_client

    # Burst 25 concurrent /healthz probes
    health_responses = await asyncio.gather(*[client.get("/api/v1/healthz") for _ in range(25)])
    assert all(r.status_code == 200 for r in health_responses)

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "load-admin@example.com", "password": "LoadAdmin123!"},
    )
    assert login.status_code == 200
    csrf = login.json()["csrf_token"]

    # Concurrent read-only brief & knowledge queries (10 in-flight)
    reads = await asyncio.gather(
        *[
            client.get(
                f"/api/v1/projects/{project.id}/brief",
                headers={CSRF_HEADER_NAME: csrf},
            )
            for _ in range(10)
        ]
    )
    assert all(r.status_code == 200 for r in reads)

    # Burst past the login IP rate limit (20/min -> 429 on 22 parallel attempts)
    bad_attempts = await asyncio.gather(
        *[
            client.post(
                "/api/v1/auth/login",
                json={"email": "nobody@example.com", "password": "WrongPassword123!"},
            )
            for _ in range(22)
        ]
    )
    status_codes = {r.status_code for r in bad_attempts}
    assert 429 in status_codes
