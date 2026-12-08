"""Tests for /api/v1/version endpoint and sanitized diagnostics output."""

from collections.abc import AsyncGenerator

import pytest
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_db_session
from app.main import create_app
from httpx import ASGITransport, AsyncClient
from scripts.diagnostics import collect_diagnostics, sanitize_diagnostics_text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


@pytest.fixture
async def version_client(test_settings: Settings) -> AsyncGenerator[AsyncClient, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as session:
            yield session

    app = create_app(test_settings)
    app.dependency_overrides[get_db_session] = override_get_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client

    await engine.dispose()


async def test_version_endpoint_returns_non_secret_metadata(
    version_client: AsyncClient,
) -> None:
    resp = await version_client.get("/api/v1/version")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {"app_version", "git_commit", "build_date", "schema_revision"}
    assert body["app_version"] == "0.1.0"
    assert body["git_commit"]
    assert body["build_date"]


def test_diagnostics_sanitizer_strips_secrets_emails_and_repo_content() -> None:
    sample = (
        "Authorization: Bearer super_secret_token_value\n"
        "GITHUB=ghp_1234567890abcdefghijklmnop\n"
        "GITLAB=glpat-abcdef1234567890abcd\n"
        "ANTHROPIC=sk-ant-api03-abcdefghijklmnop123456\n"
        "DATABASE_URL=postgresql+asyncpg://admin:supersecretpw@db.internal:5432/sourcewise\n"
        "User email: pm.alice@acme-corp.example\n"
        '<untrusted_repo_data path="secret.py">\nSECRET_CODE=123\n</untrusted_repo_data>\n'
        '{"quoted_snippet": "if amount > 5000:", "level": "info"}\n'
    )
    cleaned = sanitize_diagnostics_text(sample)
    assert "super_secret_token_value" not in cleaned
    assert "ghp_1234567890" not in cleaned
    assert "glpat-abcdef1234567890" not in cleaned
    assert "sk-ant-api03" not in cleaned
    assert "supersecretpw" not in cleaned
    assert "pm.alice@acme-corp.example" not in cleaned
    assert "SECRET_CODE=123" not in cleaned
    assert "if amount > 5000:" not in cleaned
    assert "[REDACTED_EMAIL]" in cleaned
    assert "[REDACTED_REPO_CONTENT]" in cleaned


def test_collect_diagnostics_runs_safely_when_services_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("scripts.diagnostics._run_cmd", lambda args, cwd=None, timeout=10: "ok")
    monkeypatch.setattr("scripts.diagnostics._fetch_json", lambda url: '{"status": "ok"}')
    report = collect_diagnostics("http://localhost:8000/api/v1")
    assert "SourceWise Diagnostics Report" in report
    assert "Runtime Environment" in report
    assert "Service Health & Version" in report
