"""LLM and embedding provider interfaces, prompt budgeting, breaker, and JSON repair."""

import asyncio
import inspect
import json
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol, TypeVar
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.db.models import LLMUsage
from app.llm.presets import resolve_model_capability
from app.llm.rate_limit import RateLimitWaitCallback

logger = get_logger(__name__)

ModelTier = Literal["fast", "strong"]
TModel = TypeVar("TModel", bound=BaseModel)


@dataclass(frozen=True)
class LLMToolCall:
    """Normalized tool invocation returned by an LLM provider."""

    id: str
    name: str
    arguments_json: str


@dataclass(frozen=True)
class LLMResult:
    """Normalized completion payload, token counts, cost, and optional tool calls."""

    text: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    cache_hit: bool = False
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    latency_ms: int = 0
    finish_reason: str | None = None


class LLMProvider(Protocol):
    """Abstract interface for chat, tool-calling, streaming, and structured LLM providers."""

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
    dimensions: int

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


def estimate_cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
    capability_overrides: dict[str, dict[str, Any]] | None = None,
) -> float:
    """Estimate token cost in USD using the model capability pricing table."""
    cap = resolve_model_capability(model, capability_overrides)
    cost = (
        input_tokens * cap.input_price_per_million + output_tokens * cap.output_price_per_million
    ) / 1_000_000
    return round(cost, 6)


def estimate_token_count(text: str) -> int:
    """Conservative token count approximation (~4 characters per token)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def budget_prompt_segments(
    *,
    system_prompt: str,
    header_prompt: str,
    segments: Sequence[str],
    model_id: str,
    max_output_tokens: int = 2000,
    capability_overrides: dict[str, dict[str, Any]] | None = None,
) -> str:
    """Fit variable prompt segments within the selected model's context window budget."""
    cap = resolve_model_capability(model_id, capability_overrides)
    reserved = estimate_token_count(system_prompt) + estimate_token_count(header_prompt)
    available_tokens = max(512, cap.context_window - max_output_tokens - reserved - 256)
    char_budget = available_tokens * 4

    kept: list[str] = []
    used_chars = 0
    for seg in segments:
        if used_chars + len(seg) + 2 <= char_budget:
            kept.append(seg)
            used_chars += len(seg) + 2
        elif not kept and char_budget > 200:
            kept.append(seg[:char_budget])
            break
        else:
            break

    if not kept:
        return header_prompt
    return f"{header_prompt}\n\n" + "\n\n".join(kept)


def active_model_for_provider(provider: LLMProvider, tier: ModelTier) -> str:
    """Resolve the model name a provider uses for tier."""
    model_for = getattr(provider, "model_for", None)
    if callable(model_for):
        return str(model_for(tier))
    if tier == "fast":
        return str(getattr(provider, "_fast_model", "fake-fast"))
    return str(getattr(provider, "_strong_model", "fake-strong"))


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


async def _invoke_complete(
    provider: LLMProvider,
    *,
    system_prompt: str,
    user_prompt: str,
    tier: ModelTier,
    temperature: float,
    max_tokens: int,
    json_mode: bool,
    on_rate_limit_wait: RateLimitWaitCallback | None,
) -> LLMResult:
    """Invoke provider.complete passing optional kwargs only when the adapter accepts them."""
    kwargs: dict[str, Any] = {
        "system_prompt": system_prompt,
        "user_prompt": user_prompt,
        "tier": tier,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    sig = inspect.signature(provider.complete)
    if "json_mode" in sig.parameters:
        kwargs["json_mode"] = json_mode
    if "on_rate_limit_wait" in sig.parameters:
        kwargs["on_rate_limit_wait"] = on_rate_limit_wait
    return await provider.complete(**kwargs)


async def complete_structured_with_repair(
    provider: LLMProvider,
    *,
    system_prompt: str,
    user_prompt: str,
    schema: type[TModel],
    tier: ModelTier = "fast",
    max_tokens: int = 2200,
    on_rate_limit_wait: RateLimitWaitCallback | None = None,
) -> tuple[TModel, LLMResult]:
    """Invoke LLM and validate Pydantic JSON output, repairing once + retrying with backoff."""
    model_id = active_model_for_provider(provider, tier)
    overrides = getattr(provider, "capability_overrides", None)
    cap = resolve_model_capability(model_id, overrides)

    schema_hint = json.dumps(schema.model_json_schema(), indent=2)
    full_user = f"{user_prompt}\n\nRespond strictly with JSON matching this schema:\n{schema_hint}"

    last_error: Exception | None = None
    for attempt in range(2):
        res = await _invoke_complete(
            provider,
            system_prompt=system_prompt,
            user_prompt=full_user,
            tier=tier,
            temperature=0.0,
            max_tokens=max_tokens,
            json_mode=cap.supports_json_mode,
            on_rate_limit_wait=on_rate_limit_wait,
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
                await asyncio.sleep(0.25)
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


class FallbackLLMProvider:
    """Wrapper invoking a secondary LLMProvider when the primary fails or opens its breaker."""

    def __init__(self, primary: LLMProvider, fallback: LLMProvider) -> None:
        self._primary = primary
        self._fallback = fallback
        self.provider_name = primary.provider_name
        self.capability_overrides = getattr(primary, "capability_overrides", None)

    def model_for(self, tier: ModelTier) -> str:
        return active_model_for_provider(self._primary, tier)

    async def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
        json_mode: bool = False,
        on_rate_limit_wait: RateLimitWaitCallback | None = None,
    ) -> LLMResult:
        try:
            return await _invoke_complete(
                self._primary,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                tier=tier,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
                on_rate_limit_wait=on_rate_limit_wait,
            )
        except Exception as exc:
            logger.warning(
                "llm_primary_failed_switching_to_fallback",
                primary=self._primary.provider_name,
                fallback=self._fallback.provider_name,
                error=str(exc)[:200],
            )
            return await _invoke_complete(
                self._fallback,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                tier=tier,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
                on_rate_limit_wait=on_rate_limit_wait,
            )

    async def stream(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
    ) -> AsyncIterator[str]:
        try:
            async for chunk in self._primary.stream(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                tier=tier,
                temperature=temperature,
                max_tokens=max_tokens,
            ):
                yield chunk
        except Exception as exc:
            logger.warning(
                "llm_stream_primary_failed_switching_to_fallback",
                primary=self._primary.provider_name,
                fallback=self._fallback.provider_name,
                error=str(exc)[:200],
            )
            async for chunk in self._fallback.stream(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                tier=tier,
                temperature=temperature,
                max_tokens=max_tokens,
            ):
                yield chunk
