"""Shared pytest fixtures for SourceWise API unit and integration tests."""

from collections.abc import AsyncGenerator

import pytest
from app.core.config import Settings
from app.db import models  # noqa: F401
from app.db.base import Base
from cryptography.fernet import Fernet
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated test settings using fake LLM/embedding providers."""
    return Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        redis_url="redis://localhost:6379/15",
        jwt_secret_key="test-jwt-secret-key-for-unit-tests-only-32bytes",
        token_encryption_key=Fernet.generate_key().decode("utf-8"),
        llm_provider="fake",
        embedding_provider="fake",
        allow_local_fixture_repos=True,
        allow_demo_accounts=True,
        cookie_secure=False,
    )


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provide an isolated async SQLAlchemy session with fresh schema per test."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()
