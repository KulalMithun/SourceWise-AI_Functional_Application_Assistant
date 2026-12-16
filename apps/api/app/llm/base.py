"""LLM and embedding provider interfaces, prompt budgeting, breaker, and JSON repair."""

import asyncio
import inspect
import json
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol, TypeVar, get_args, get_origin
from uuid import UUID

from pydantic import BaseModel, ValidationError
from pydantic_core import PydanticUndefined
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.db.models import LLMUsage, Project
from app.llm.presets import resolve_model_capability
from app.llm.rate_limit import RateLimitWaitCallback

logger = get_logger(__name__)

ModelTier = Literal["fast", "strong"]
TModel = TypeVar("TModel", bound=BaseModel)


class LLMRateLimitError(AppError):
    """Raised when an LLM provider remains rate-limited after retries."""

    def __init__(self, detail: str = "Provider Rate Limit Exceeded") -> None:
        super().__init__(
            status_code=503,
            title="AI Provider Rate Limited",
            detail=detail,
        )


class LLMEmptyResponseError(AppError):
    """Raised when an LLM provider returns an empty or whitespace-only response."""

    def __init__(self, detail: str = "AI provider returned an empty response.") -> None:
        super().__init__(
            status_code=502,
            title="AI Provider Empty Response",
            detail=detail,
        )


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
    """Persist token usage in an isolated session/savepoint so FK errors never crash ingestion."""
    usage_row = LLMUsage(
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

    async def _write_with_project_check(target_db: AsyncSession) -> bool:
        if project_id is not None:
            exists = (
                await target_db.execute(select(1).where(Project.id == project_id))
            ).scalar_one_or_none()
            if exists is None:
                logger.warning(
                    "llm_usage_skipped_missing_project",
                    project_id=str(project_id),
                    operation=operation,
                    provider=result.provider,
                    model=result.model,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                )
                return False
        target_db.add(usage_row)
        await target_db.flush()
        return True

    # Use an isolated session for PostgreSQL so any FK/IntegrityError never rolls back the
    # caller's transaction.
    # For in-memory SQLite test sessions, use a SAVEPOINT (begin_nested) on the test session.
    is_postgres = bool(db.bind and db.bind.dialect.name == "postgresql")
    if is_postgres:
        from app.db.session import get_session_factory

        factory = get_session_factory()
        async with factory() as usage_db:
            try:
                wrote = await _write_with_project_check(usage_db)
                if wrote:
                    await usage_db.commit()
            except IntegrityError as exc:
                await usage_db.rollback()
                logger.warning(
                    "llm_usage_integrity_error_skipped",
                    project_id=str(project_id) if project_id else None,
                    operation=operation,
                    error=str(exc)[:200],
                )
            finally:
                await usage_db.close()
        return

    try:
        async with db.begin_nested():
            await _write_with_project_check(db)
    except IntegrityError as exc:
        logger.warning(
            "llm_usage_integrity_error_skipped",
            project_id=str(project_id) if project_id else None,
            operation=operation,
            error=str(exc)[:200],
        )


def _strip_markdown_fences(raw: str) -> str:
    """Remove leading/trailing markdown code fences even when closing fence is truncated."""
    stripped = raw.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].lstrip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    return stripped


def _extract_json_block(raw: str) -> str:
    stripped = _strip_markdown_fences(raw)
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end != -1 and end >= start:
        return stripped[start : end + 1]
    if start != -1:
        return stripped[start:]
    return stripped


def repair_json_text(raw: str) -> str:
    """Attempt to repair truncated or slightly malformed JSON (trailing commas, open brackets)."""
    text = _extract_json_block(raw).strip()
    if not text:
        return "{}"

    out: list[str] = []
    stack: list[str] = []
    in_string = False
    escape = False
    i = 0
    n = len(text)

    while i < n:
        ch = text[i]
        if in_string:
            if escape:
                out.append(ch)
                escape = False
            elif ch == "\\":
                out.append(ch)
                escape = True
            elif ch == '"':
                out.append(ch)
                in_string = False
            elif ch in "\r\n":
                out.append("\\n")
            else:
                out.append(ch)
        else:
            if ch == '"':
                out.append(ch)
                in_string = True
            elif ch in "{[":
                out.append(ch)
                stack.append(ch)
            elif ch in "}]":
                # Drop trailing comma right before closing bracket
                while out and out[-1] in " \t\r\n":
                    out.pop()
                if out and out[-1] == ",":
                    out.pop()
                expected = "{" if ch == "}" else "["
                if stack and stack[-1] == expected:
                    stack.pop()
                    out.append(ch)
            else:
                out.append(ch)
        i += 1

    if in_string:
        if escape and out:
            out.pop()
        out.append('"')

    repaired = "".join(out).rstrip()

    # If truncated right after a colon or comma, trim dangling incomplete key/colon
    while repaired and repaired[-1] in ",:":
        if repaired[-1] == ":":
            # Drop the incomplete `"key":` pair back to the previous `,` or `{`
            last_sep = max(repaired.rfind(","), repaired.rfind("{"))
            if last_sep != -1:
                repaired = repaired[: last_sep + 1].rstrip()
                continue
        repaired = repaired[:-1].rstrip()

    # If inside an object and the last token is a bare key without `: value`, drop it
    if stack and stack[-1] == "{" and repaired.endswith('"'):
        # Check if there is a `,` or `{` before this trailing string without a `:` after it
        last_comma = repaired.rfind(",")
        last_brace = repaired.rfind("{")
        last_colon = repaired.rfind(":")
        boundary = max(last_comma, last_brace)
        if boundary > last_colon:
            repaired = (
                repaired[:boundary].rstrip()
                if repaired[boundary] == ","
                else repaired[: boundary + 1]
            )

    for opener in reversed(stack):
        repaired += "}" if opener == "{" else "]"

    return repaired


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


def _example_value_for_annotation(annotation: Any, field_name: str, depth: int = 0) -> Any:
    """Build a concrete literal example value from a Pydantic field annotation.

    This never returns JSON Schema.
    """
    if depth > 4:
        return "..."
    origin = get_origin(annotation)
    if origin is Literal:
        args = get_args(annotation)
        return args[0] if args else "value"
    if origin in (list, tuple, set):
        args = get_args(annotation)
        inner = args[0] if args else str
        return [_example_value_for_annotation(inner, field_name, depth + 1)]
    if origin is dict:
        return {"key": "value"}
    # Handle Union / Optional (e.g. str | None)
    args = get_args(annotation)
    if args:
        non_none = [a for a in args if a is not type(None)]
        if non_none:
            return _example_value_for_annotation(non_none[0], field_name, depth + 1)
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return _build_literal_example_dict(annotation, depth + 1)
    if annotation is bool:
        return False
    if annotation is int:
        return 1
    if annotation is float:
        return 0.9
    return f"<{field_name}>"


def _build_literal_example_dict(schema: type[BaseModel], depth: int = 0) -> dict[str, Any]:
    example: dict[str, Any] = {}
    for name, field_info in schema.model_fields.items():
        default = field_info.default
        if default is not PydanticUndefined and (
            isinstance(default, bool | int | float)
            or (isinstance(default, str) and bool(default.strip()))
        ):
            example[name] = default
        else:
            example[name] = _example_value_for_annotation(field_info.annotation, name, depth)
    return example


def build_literal_json_example(schema: type[BaseModel]) -> str:
    """Return a concrete JSON example string instead of a raw JSON Schema definition."""
    return json.dumps(_build_literal_example_dict(schema), indent=2)


def _is_json_schema_echo(raw_json: str) -> bool:
    """Detect when a small model echoes a JSON Schema ($defs / type: object) instead of data."""
    try:
        parsed = json.loads(raw_json)
    except Exception:
        return False
    if not isinstance(parsed, dict):
        return False
    if "$defs" in parsed or "$schema" in parsed:
        return True
    return parsed.get("type") == "object" and "properties" in parsed


async def complete_structured_with_repair(
    provider: LLMProvider,
    *,
    system_prompt: str,
    user_prompt: str,
    schema: type[TModel],
    tier: ModelTier = "fast",
    max_tokens: int = 2200,
    fallback_provider: LLMProvider | None = None,
    on_rate_limit_wait: RateLimitWaitCallback | None = None,
) -> tuple[TModel, LLMResult]:
    """Invoke LLM and validate Pydantic JSON output, repairing truncation and falling back."""
    effective_fallback = fallback_provider
    if effective_fallback is None and isinstance(provider, FallbackLLMProvider):
        effective_fallback = provider._fallback

    strict_suffix = (
        "You are a strict JSON generator. Do not output JSON schema definitions "
        "($defs, properties, or type: object). "
        "Return ONLY valid JSON. Do not include markdown formatting, explanations, or backticks."
    )
    example_json = build_literal_json_example(schema)

    async def _attempt_on_provider(
        target_provider: LLMProvider,
        *,
        target_tier: ModelTier,
    ) -> tuple[TModel, LLMResult] | Exception:
        model_id = active_model_for_provider(target_provider, target_tier)
        overrides = getattr(target_provider, "capability_overrides", None)
        cap = resolve_model_capability(model_id, overrides)
        prompt_text = (
            f"{user_prompt}\n\n{strict_suffix}\n"
            f"Output a JSON object matching this exact structure, filling in real values:\n"
            f"{example_json}"
        )
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                res = await _invoke_complete(
                    target_provider,
                    system_prompt=system_prompt,
                    user_prompt=prompt_text,
                    tier=target_tier,
                    temperature=0.0,
                    max_tokens=max_tokens,
                    json_mode=cap.supports_json_mode,
                    on_rate_limit_wait=on_rate_limit_wait,
                )
                if not res.text or not res.text.strip():
                    raise LLMEmptyResponseError(
                        f"Provider '{target_provider.provider_name}' ({model_id}) returned "
                        "an empty response."
                    )
            except (LLMRateLimitError, LLMEmptyResponseError) as exc:
                last_exc = exc
                logger.warning(
                    "llm_structured_retryable_failure",
                    attempt=attempt + 1,
                    model=model_id,
                    error=str(exc)[:200],
                )
                if attempt == 0:
                    await asyncio.sleep(1.0 * (2**attempt))
                    continue
                break

            candidate_json = _extract_json_block(res.text)
            schema_echo = False
            for payload_text in (candidate_json, repair_json_text(res.text)):
                if _is_json_schema_echo(payload_text):
                    schema_echo = True
                    last_exc = ValueError(
                        "Model returned a JSON Schema definition ($defs / type: "
                        "object) instead of data."
                    )
                    break
                try:
                    parsed = schema.model_validate_json(payload_text)
                    return parsed, res
                except (ValidationError, ValueError) as exc:
                    last_exc = exc

            logger.warning(
                "llm_structured_repair_attempt",
                attempt=attempt + 1,
                model=model_id,
                schema_echo=schema_echo,
                error=str(last_exc)[:200],
            )
            if attempt == 0:
                await asyncio.sleep(0.5)
                if schema_echo:
                    prompt_text = (
                        "You returned a JSON Schema definition ($defs / type: object) "
                        "instead of actual data. "
                        "Do NOT output schema metadata.\n"
                        f"{strict_suffix}\n"
                        "Fill in concrete values matching this exact JSON example:\n"
                        f"{example_json}\n\n"
                        f"Original task:\n{user_prompt[:3000]}"
                    )
                else:
                    prompt_text = (
                        f"Your previous response failed validation:\n{last_exc}\n\n"
                        f"Previous output:\n{res.text[:2000]}\n\n"
                        f"{strict_suffix}\nOutput a JSON object matching this exact "
                        f"example:\n{example_json}"
                    )
        assert last_exc is not None
        return last_exc

    primary_outcome = await _attempt_on_provider(provider, target_tier=tier)
    if not isinstance(primary_outcome, Exception):
        return primary_outcome

    if effective_fallback is not None:
        logger.warning(
            "llm_structured_switching_to_fallback_model",
            primary=provider.provider_name,
            fallback=effective_fallback.provider_name,
            error=str(primary_outcome)[:200],
        )
        fallback_outcome = await _attempt_on_provider(effective_fallback, target_tier="strong")
        if not isinstance(fallback_outcome, Exception):
            return fallback_outcome
        primary_outcome = fallback_outcome

    if isinstance(primary_outcome, LLMRateLimitError | LLMEmptyResponseError):
        raise primary_outcome

    raise AppError(
        status_code=502,
        title="Structured Output Failed",
        detail=f"AI output could not be validated after repair attempt: {primary_outcome}",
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
