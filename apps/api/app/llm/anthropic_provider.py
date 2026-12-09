"""Anthropic Claude LLM provider with tiering, prompt caching, rate-limit bucket, and retries."""

import asyncio
import time
from collections.abc import AsyncIterator
from typing import Any

import anthropic

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import get_logger, scrub_log_string
from app.llm.base import (
    CircuitBreaker,
    LLMResult,
    ModelTier,
    estimate_cost_usd,
    estimate_token_count,
)
from app.llm.presets import resolve_model_capability
from app.llm.rate_limit import (
    ProviderTokenBucket,
    RateLimitWaitCallback,
    parse_rate_limit_wait_seconds,
)

logger = get_logger(__name__)


class AnthropicLLMProvider:
    """Official Anthropic SDK adapter implementing LLMProvider."""

    provider_name = "anthropic"

    def __init__(
        self,
        settings: Settings,
        *,
        api_key: str | None = None,
        bulk_model: str | None = None,
        answer_model: str | None = None,
        capability_overrides: dict[str, dict[str, Any]] | None = None,
        breaker: CircuitBreaker | None = None,
        token_bucket: ProviderTokenBucket | None = None,
    ) -> None:
        resolved_key = api_key or settings.anthropic_api_key or settings.llm_api_key
        if not resolved_key:
            raise AppError(
                status_code=503,
                title="Anthropic Key Not Configured",
                detail="ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic.",
            )
        self._client = anthropic.AsyncAnthropic(api_key=resolved_key, timeout=60.0)
        self._fast_model = bulk_model or settings.llm_fast_model
        self._strong_model = answer_model or settings.llm_strong_model
        self.capability_overrides = capability_overrides
        self._breaker = breaker or CircuitBreaker()
        self._bucket = token_bucket or ProviderTokenBucket()
        self._rpm_default = settings.llm_rpm_limit
        self._tpm_default = settings.llm_tpm_limit

    def model_for(self, tier: ModelTier) -> str:
        return self._fast_model if tier == "fast" else self._strong_model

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
        _ = json_mode
        self._breaker.ensure_closed()
        model = self.model_for(tier)
        cap = resolve_model_capability(model, self.capability_overrides)
        est_tokens = max(
            64,
            estimate_token_count(system_prompt)
            + estimate_token_count(user_prompt)
            + min(max_tokens, 500),
        )
        t_start = time.monotonic()

        for attempt in range(4):
            await self._bucket.acquire(
                provider=self.provider_name,
                model=model,
                estimated_tokens=est_tokens,
                rpm_limit=cap.rpm_limit or self._rpm_default,
                tpm_limit=cap.tpm_limit or self._tpm_default,
                on_wait=on_rate_limit_wait,
            )
            try:
                resp = await self._client.messages.create(
                    model=model,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    system=[
                        {
                            "type": "text",
                            "text": system_prompt,
                            "cache_control": {"type": "ephemeral"},
                        }
                    ],
                    messages=[{"role": "user", "content": user_prompt}],
                )
                self._breaker.record_success()
                text = "".join(
                    block.text
                    for block in resp.content
                    if isinstance(block, anthropic.types.TextBlock)
                )
                in_tok = int(getattr(resp.usage, "input_tokens", 0))
                out_tok = int(getattr(resp.usage, "output_tokens", 0))
                cache_read = int(getattr(resp.usage, "cache_read_input_tokens", 0) or 0)
                return LLMResult(
                    text=text,
                    provider=self.provider_name,
                    model=model,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    estimated_cost_usd=estimate_cost_usd(
                        model, in_tok, out_tok, self.capability_overrides
                    ),
                    cache_hit=cache_read > 0,
                    latency_ms=int((time.monotonic() - t_start) * 1000),
                    finish_reason=getattr(resp, "stop_reason", None),
                )
            except (
                anthropic.RateLimitError,
                anthropic.APIConnectionError,
                anthropic.APITimeoutError,
            ) as exc:
                raw_resp = getattr(exc, "response", None)
                headers = (
                    {str(k): str(v) for k, v in raw_resp.headers.items()}
                    if raw_resp is not None and getattr(raw_resp, "headers", None) is not None
                    else {}
                )
                wait_sec = parse_rate_limit_wait_seconds(headers, attempt=attempt)
                logger.warning(
                    "anthropic_retryable_error",
                    attempt=attempt + 1,
                    wait_seconds=wait_sec,
                    error=scrub_log_string(str(exc)[:200]),
                )
                if attempt >= 3:
                    self._breaker.record_failure()
                    raise AppError(
                        status_code=503,
                        title="AI Provider Unavailable",
                        detail="Anthropic API failed after retries.",
                    ) from exc
                if on_rate_limit_wait is not None:
                    await on_rate_limit_wait(
                        wait_sec,
                        f"waiting for provider rate limit ({wait_sec:.1f}s)",
                    )
                await asyncio.sleep(wait_sec)
            except anthropic.APIError as exc:
                self._breaker.record_failure()
                raise AppError(
                    status_code=502,
                    title="AI Provider Error",
                    detail=(
                        "Anthropic request failed with status "
                        f"{getattr(exc, 'status_code', 'unknown')}."
                    ),
                ) from exc

        raise AppError(status_code=503, title="AI Provider Error", detail="Exhausted retries.")

    async def stream(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
    ) -> AsyncIterator[str]:
        self._breaker.ensure_closed()
        model = self.model_for(tier)
        cap = resolve_model_capability(model, self.capability_overrides)
        await self._bucket.acquire(
            provider=self.provider_name,
            model=model,
            estimated_tokens=max(64, estimate_token_count(system_prompt + user_prompt)),
            rpm_limit=cap.rpm_limit or self._rpm_default,
            tpm_limit=cap.tpm_limit or self._tpm_default,
        )
        try:
            async with self._client.messages.stream(
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            ) as stream:
                async for text in stream.text_stream:
                    yield text
            self._breaker.record_success()
        except Exception as exc:
            self._breaker.record_failure()
            raise AppError(
                status_code=503,
                title="AI Stream Failed",
                detail="Streaming response from Anthropic failed.",
            ) from exc
