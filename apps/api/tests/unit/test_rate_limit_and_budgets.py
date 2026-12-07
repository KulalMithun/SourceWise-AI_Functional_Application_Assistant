"""Unit tests for sliding-window rate limits and time-windowed LLM budgets."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.rate_limit import RateLimiter, RateLimitExceededError
from app.db.base import Base
from app.db.models import LLMUsage, Organization, Project
from app.llm.base import check_llm_budgets
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


async def test_rate_limiter_enforces_limit_and_sets_retry_after() -> None:
    """RateLimiter allows requests up to limit and raises 429 with Retry-After once exceeded."""
    limiter = RateLimiter(redis_client=None)
    await limiter.check("qa:user1:proj1", limit=3, window_seconds=60)
    await limiter.check("qa:user1:proj1", limit=3, window_seconds=60)
    await limiter.check("qa:user1:proj1", limit=3, window_seconds=60)

    with pytest.raises(RateLimitExceededError) as exc_info:
        await limiter.check("qa:user1:proj1", limit=3, window_seconds=60)

    assert exc_info.value.status_code == 429
    assert int(exc_info.value.headers["Retry-After"]) >= 1

    # Distinct keys remain isolated
    await limiter.check("qa:user2:proj1", limit=3, window_seconds=60)


async def test_rate_limiter_falls_back_gracefully_if_redis_errors() -> None:
    """Transient Redis errors fall back to in-process rate limiting cleanly."""
    broken_redis = MagicMock()
    broken_redis.pipeline.side_effect = RuntimeError("redis connection lost")
    limiter = RateLimiter(redis_client=broken_redis)

    await limiter.check("login:1.2.3.4", limit=1, window_seconds=60)
    with pytest.raises(RateLimitExceededError):
        await limiter.check("login:1.2.3.4", limit=1, window_seconds=60)


async def test_check_llm_budgets_respects_daily_and_monthly_windows(
    test_settings: Settings,
) -> None:
    """Verify spend caps ignore expired windows and block when current window cap is reached."""
    test_settings.global_daily_llm_budget_usd = 5.0
    test_settings.project_monthly_llm_budget_usd = 2.0

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    now = datetime.now(UTC)
    yesterday = now - timedelta(days=1, hours=1)
    prior_month = now - timedelta(days=35)

    async with factory() as db:
        org = Organization(name="Budget Org", slug="budget-org")
        db.add(org)
        await db.flush()
        project = Project(
            organization_id=org.id,
            name="Budget Project",
            slug="budget-proj",
            provider="github",
            repo_url="fixture://erp_sample",
            default_branch="main",
            status="ready",
        )
        db.add(project)
        await db.flush()

        # Prior-month spend should NOT trip current month's project cap or today's global cap
        db.add(
            LLMUsage(
                organization_id=org.id,
                project_id=project.id,
                operation="qa_answer",
                provider="anthropic",
                model="claude-sonnet-4",
                prompt_version="v1",
                input_tokens=1000,
                output_tokens=500,
                estimated_cost_usd=10.0,
                cache_hit=False,
                created_at=prior_month,
            )
        )
        # Yesterday's spend counts toward this month (if same month) OR not toward daily cap
        db.add(
            LLMUsage(
                organization_id=org.id,
                project_id=None,
                operation="file_enrichment",
                provider="anthropic",
                model="claude-3-5-haiku",
                prompt_version="v1",
                input_tokens=1000,
                output_tokens=500,
                estimated_cost_usd=6.0,
                cache_hit=False,
                created_at=yesterday,
            )
        )
        await db.flush()

        # Passes because yesterday/prior_month are outside current daily window & project=None
        await check_llm_budgets(
            db, settings=test_settings, organization_id=org.id, project_id=project.id
        )

        # Adding $2.50 today exceeds project monthly cap ($2.00)
        db.add(
            LLMUsage(
                organization_id=org.id,
                project_id=project.id,
                operation="impact_analysis",
                provider="anthropic",
                model="claude-sonnet-4",
                prompt_version="v1",
                input_tokens=2000,
                output_tokens=800,
                estimated_cost_usd=2.5,
                cache_hit=False,
                created_at=now,
            )
        )
        await db.flush()

        with pytest.raises(AppError) as proj_exc:
            await check_llm_budgets(
                db, settings=test_settings, organization_id=org.id, project_id=project.id
            )
        assert proj_exc.value.status_code == 429
        assert "Project AI Budget Reached" in proj_exc.value.title

    await engine.dispose()
