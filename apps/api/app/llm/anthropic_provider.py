"""Anthropic Claude LLM provider with tiering, prompt caching, retries, and breaker."""

import asyncio
from collections.abc import AsyncIterator

import anthropic

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.llm.base import CircuitBreaker, LLMResult, ModelTier, estimate_cost_usd

logger = get_logger(__name__)


class AnthropicLLMProvider:
    """Official Anthropic SDK adapter implementing LLMProvider."""

    provider_name = "anthropic"

    def __init__(self, settings: Settings, breaker: CircuitBreaker | None = None) -> None:
        if not settings.anthropic_api_key:
            raise AppError(
                status_code=503,
                title="Anthropic Key Not Configured",
                detail="ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic.",
            )
        self._client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, timeout=60.0)
        self._fast_model = settings.llm_fast_model
        self._strong_model = settings.llm_strong_model
        self._breaker = breaker or CircuitBreaker()

    def _model_for(self, tier: ModelTier) -> str:
        return self._fast_model if tier == "fast" else self._strong_model

    async def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
    ) -> LLMResult:
        self._breaker.ensure_closed()
        model = self._model_for(tier)
        delay = 1.0
        for attempt in range(3):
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
                    estimated_cost_usd=estimate_cost_usd(model, in_tok, out_tok),
                    cache_hit=cache_read > 0,
                )
            except (
                anthropic.RateLimitError,
                anthropic.APIConnectionError,
                anthropic.APITimeoutError,
            ) as exc:
                logger.warning("anthropic_retryable_error", attempt=attempt + 1, error=str(exc))
                if attempt == 2:
                    self._breaker.record_failure()
                    raise AppError(
                        status_code=503,
                        title="AI Provider Unavailable",
                        detail="Anthropic API failed after retries.",
                    ) from exc
                await asyncio.sleep(delay)
                delay *= 2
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
        model = self._model_for(tier)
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
