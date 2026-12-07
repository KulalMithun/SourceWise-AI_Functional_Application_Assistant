"""LLM and embedding provider interfaces, circuit breaker, budget guard, and JSON repair."""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol, TypeVar
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.db.models import LLMUsage

logger = get_logger(__name__)

ModelTier = Literal["fast", "strong"]
TModel = TypeVar("TModel", bound=BaseModel)


@dataclass(frozen=True)
class LLMResult:
    text: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    cache_hit: bool = False


class LLMProvider(Protocol):
    """Abstract interface for chat/structured LLM providers."""

    provider_name: str

    async def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
    ) -> LLMResult: ...

    def stream(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
    ) -> AsyncIterator[str]: ...


class EmbeddingProvider(Protocol):
    """Abstract interface for text embedding providers."""

    provider_name: str
    model_name: str

    async def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class CircuitBreaker:
    """Simple failure-threshold circuit breaker for external LLM calls."""

    def __init__(self, failure_threshold: int = 5, reset_timeout_seconds: float = 60.0) -> None:
        self._threshold = failure_threshold
        self._reset_timeout = reset_timeout_seconds
        self._failures = 0
        self._opened_at: float | None = None

    def ensure_closed(self) -> None:
        if self._opened_at is None:
            return
        if (time.monotonic() - self._opened_at) >= self._reset_timeout:
            self._opened_at = None
            self._failures = 0
            return
        raise AppError(
            status_code=503,
            title="AI Provider Temporarily Unavailable",
            detail=(
                "The AI reasoning provider is temporarily unavailable. "
                "Knowledge browsing remains available."
            ),
        )

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self._threshold:
            self._opened_at = time.monotonic()


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate token cost in USD using conservative published model pricing."""
    lower = model.lower()
    if "haiku" in lower or "mini" in lower:
        return round((input_tokens * 0.80 + output_tokens * 4.00) / 1_000_000, 6)
    if "sonnet" in lower or "gpt-4o" in lower:
        return round((input_tokens * 3.00 + output_tokens * 15.00) / 1_000_000, 6)
    return round((input_tokens * 1.00 + output_tokens * 3.00) / 1_000_000, 6)


async def check_llm_budgets(
    db: AsyncSession,
    *,
    settings: Settings,
    organization_id: UUID,
    project_id: UUID | None = None,
) -> None:
    """Enforce hard daily global and monthly project spend caps."""
    now = datetime.now(UTC)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = day_start.replace(day=1)

    global_spent = float(
        (
            await db.execute(
                select(func.coalesce(func.sum(LLMUsage.estimated_cost_usd), 0.0)).where(
                    LLMUsage.created_at >= day_start
                )
            )
        ).scalar_one()
    )
    if global_spent >= settings.global_daily_llm_budget_usd:
        raise AppError(
            status_code=429,
            title="Global AI Spend Cap Reached",
            detail="The workspace has reached its configured AI budget limit.",
        )

    if project_id is not None:
        proj_spent = float(
            (
                await db.execute(
                    select(func.coalesce(func.sum(LLMUsage.estimated_cost_usd), 0.0)).where(
                        LLMUsage.organization_id == organization_id,
                        LLMUsage.project_id == project_id,
                        LLMUsage.created_at >= month_start,
                    )
                )
            ).scalar_one()
        )
        if proj_spent >= settings.project_monthly_llm_budget_usd:
            raise AppError(
                status_code=429,
                title="Project AI Budget Reached",
                detail="This project has reached its configured monthly AI token budget.",
            )


async def record_llm_usage(
    db: AsyncSession,
    *,
    organization_id: UUID,
    project_id: UUID | None,
    user_id: UUID | None,
    operation: str,
    prompt_version: str,
    result: LLMResult,
) -> None:
    """Persist token usage and cost telemetry."""
    db.add(
        LLMUsage(
            organization_id=organization_id,
            project_id=project_id,
            user_id=user_id,
            operation=operation,
            provider=result.provider,
            model=result.model,
            prompt_version=prompt_version,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            estimated_cost_usd=result.estimated_cost_usd,
            cache_hit=result.cache_hit,
        )
    )
    await db.flush()


def _extract_json_block(raw: str) -> str:
    stripped = raw.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3:
            stripped = "\n".join(lines[1:-1]).strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end != -1 and end >= start:
        return stripped[start : end + 1]
    return stripped


async def complete_structured_with_repair(
    provider: LLMProvider,
    *,
    system_prompt: str,
    user_prompt: str,
    schema: type[TModel],
    tier: ModelTier = "fast",
    max_tokens: int = 2200,
) -> tuple[TModel, LLMResult]:
    """Invoke LLM and validate Pydantic JSON output, repairing once + retrying with backoff."""
    schema_hint = json.dumps(schema.model_json_schema(), indent=2)
    full_user = f"{user_prompt}\n\nRespond strictly with JSON matching this schema:\n{schema_hint}"

    last_error: Exception | None = None
    for attempt in range(2):
        res = await provider.complete(
            system_prompt=system_prompt,
            user_prompt=full_user,
            tier=tier,
            temperature=0.0,
            max_tokens=max_tokens,
        )
        candidate_json = _extract_json_block(res.text)
        try:
            parsed = schema.model_validate_json(candidate_json)
            return parsed, res
        except (ValidationError, ValueError) as exc:
            last_error = exc
            logger.warning(
                "llm_structured_repair_attempt", attempt=attempt + 1, error=str(exc)[:200]
            )
            if attempt == 0:
                await asyncio.sleep(0.5)
                full_user = (
                    f"Your previous response failed JSON schema validation:\n{exc}\n\n"
                    f"Previous output:\n{res.text[:2000]}\n\n"
                    f"Return ONLY valid JSON matching:\n{schema_hint}"
                )

    raise AppError(
        status_code=502,
        title="Structured Output Failed",
        detail=f"AI output could not be validated after repair attempt: {last_error}",
    )
