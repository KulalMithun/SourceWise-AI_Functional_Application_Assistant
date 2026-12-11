"""OpenAI-compatible LLM/embedding adapters, local semantic embeddings, and Voyage."""

import asyncio
import hashlib
import math
import re
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    BadRequestError,
    RateLimitError,
    UnprocessableEntityError,
)

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import get_logger, scrub_log_string
from app.core.ssrf import (
    SSRFError,
    build_ssrf_safe_async_http_client,
    validate_llm_base_url,
)
from app.llm.base import (
    CircuitBreaker,
    LLMEmptyResponseError,
    LLMRateLimitError,
    LLMResult,
    LLMToolCall,
    ModelTier,
    estimate_cost_usd,
    estimate_token_count,
)
from app.llm.presets import (
    resolve_embedding_dimensions,
    resolve_model_capability,
)
from app.llm.rate_limit import (
    ProviderTokenBucket,
    RateLimitWaitCallback,
    parse_rate_limit_wait_seconds,
)

logger = get_logger(__name__)

_TOKEN_SUBWORD_RE = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z][a-z]|\b)|[0-9]+")
_RAW_WORD_RE = re.compile(r"[a-zA-Z0-9_]{2,}")


def _extract_code_features(text: str) -> list[str]:
    """Extract subwords, identifiers, and character trigrams for local semantic indexing."""
    subwords = [m.lower() for m in _TOKEN_SUBWORD_RE.findall(text) if len(m) >= 2]
    words = _RAW_WORD_RE.findall(text.lower())
    features = list(subwords) + words
    for w in words:
        if 3 <= len(w) <= 24:
            for i in range(len(w) - 2):
                features.append(f"3g:{w[i : i + 3]}")
    return features


class LocalEmbeddingProvider:
    """Zero-network local 384-dim code embedding provider for chat-only deployments."""

    provider_name = "local"

    def __init__(
        self,
        *,
        model_name: str = "local-code-384",
        dimensions: int = 384,
    ) -> None:
        self.model_name = model_name
        self.dimensions = dimensions

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dimensions
            feats = _extract_code_features(text)
            if not feats:
                vec[0] = 1.0
                vectors.append(vec)
                continue
            for feat in feats:
                digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
                idx = int.from_bytes(digest[:4], "big") % self.dimensions
                sign = 1.0 if digest[4] % 2 == 0 else -1.0
                weight = 1.5 if not feat.startswith("3g:") else 0.5
                vec[idx] += sign * weight
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([round(v / norm, 6) for v in vec])
        return vectors


class OpenAICompatibleProvider:
    """Async OpenAI SDK adapter for OpenAI, Groq, OpenRouter, Gemini, DeepSeek, Ollama, etc."""

    def __init__(
        self,
        settings: Settings,
        *,
        provider_name: str = "openai",
        base_url: str | None = None,
        api_key: str | None = None,
        bulk_model: str | None = None,
        answer_model: str | None = None,
        capability_overrides: dict[str, dict[str, Any]] | None = None,
        breaker: CircuitBreaker | None = None,
        token_bucket: ProviderTokenBucket | None = None,
        http_client: httpx.AsyncClient | None = None,
        validate_url: bool = True,
    ) -> None:
        self.provider_name = provider_name
        resolved_base = (base_url or settings.llm_base_url or settings.openai_base_url).strip()
        resolved_key = (api_key if api_key is not None else settings.llm_api_key) or (
            settings.openai_api_key
        )
        is_local_ollama = provider_name == "ollama"

        if validate_url and resolved_base:
            resolved_base = validate_llm_base_url(resolved_base, settings, resolve_dns=True)

        if not resolved_key and not is_local_ollama and not resolved_base:
            raise AppError(
                status_code=503,
                title="AI Provider Key Not Configured",
                detail=f"An API key or base URL is required for provider '{provider_name}'.",
            )

        request_timeout = 180.0 if is_local_ollama else 60.0
        self._owns_http_client = http_client is None
        self._http_client = http_client or build_ssrf_safe_async_http_client(
            timeout_seconds=request_timeout
        )
        self._client = AsyncOpenAI(
            api_key=resolved_key or ("ollama" if is_local_ollama else "custom"),
            base_url=resolved_base or None,
            timeout=request_timeout,
            max_retries=0,
            http_client=self._http_client,
        )
        self._fast_model = bulk_model or settings.llm_fast_model
        self._strong_model = answer_model or settings.llm_strong_model
        self.capability_overrides = capability_overrides
        self._breaker = breaker or CircuitBreaker()
        self._bucket = token_bucket or ProviderTokenBucket()
        self._rpm_default = settings.llm_rpm_limit
        self._tpm_default = settings.llm_tpm_limit

    def model_for(self, tier: ModelTier) -> str:
        return self._fast_model if tier == "fast" else self._strong_model

    async def close(self) -> None:
        """Close owned underlying httpx client cleanly."""
        if self._owns_http_client:
            await self._http_client.aclose()

    @staticmethod
    def _headers_from_exc(exc: APIStatusError) -> dict[str, str]:
        resp = getattr(exc, "response", None)
        if resp is None or getattr(resp, "headers", None) is None:
            return {}
        return {str(k): str(v) for k, v in resp.headers.items()}

    async def complete_chat(
        self,
        *,
        messages: list[dict[str, Any]],
        tier: ModelTier = "strong",
        model_override: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 2000,
        tools: list[dict[str, Any]] | None = None,
        json_mode: bool = False,
        on_rate_limit_wait: RateLimitWaitCallback | None = None,
    ) -> LLMResult:
        """Execute chat completion with tools, JSON mode, fallback downgrade, and 429 wait."""
        self._breaker.ensure_closed()
        model = model_override or self.model_for(tier)
        cap = resolve_model_capability(model, self.capability_overrides)

        use_tools = bool(tools) and cap.supports_tools
        use_json_mode = bool(json_mode) and cap.supports_json_mode

        prompt_chars = sum(len(str(m.get("content", ""))) for m in messages)
        est_tokens = max(64, estimate_token_count("x" * prompt_chars) + min(max_tokens, 500))
        rpm_cap = cap.rpm_limit or self._rpm_default
        tpm_cap = cap.tpm_limit or self._tpm_default

        max_attempts = 5
        t_start = time.monotonic()

        for attempt in range(max_attempts):
            if self.provider_name != "ollama":
                await self._bucket.acquire(
                    provider=self.provider_name,
                    model=model,
                    estimated_tokens=est_tokens,
                    rpm_limit=rpm_cap,
                    tpm_limit=tpm_cap,
                    on_wait=on_rate_limit_wait,
                )
            kwargs: dict[str, Any] = {
                "model": model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "messages": messages,
            }
            if use_json_mode:
                kwargs["response_format"] = {"type": "json_object"}
            if use_tools and tools:
                kwargs["tools"] = tools

            try:
                resp = await self._client.chat.completions.create(**kwargs)
                self._breaker.record_success()
                choice = resp.choices[0]
                msg = choice.message
                content = msg.content or ""
                parsed_tools: list[LLMToolCall] = []
                for tc in getattr(msg, "tool_calls", None) or []:
                    fn = getattr(tc, "function", None)
                    if fn is not None:
                        parsed_tools.append(
                            LLMToolCall(
                                id=str(getattr(tc, "id", "")),
                                name=str(getattr(fn, "name", "")),
                                arguments_json=str(getattr(fn, "arguments", "{}")),
                            )
                        )
                if not content.strip() and not parsed_tools:
                    if attempt < max_attempts - 1:
                        wait_sec = min(16.0, 1.0 * (2**attempt))
                        logger.warning(
                            "openai_compatible_empty_response_retry",
                            provider=self.provider_name,
                            model=model,
                            attempt=attempt + 1,
                            wait_seconds=wait_sec,
                        )
                        await asyncio.sleep(wait_sec)
                        continue
                    self._breaker.record_failure()
                    raise LLMEmptyResponseError(
                        f"Failed after {max_attempts} attempts: Provider '{self.provider_name}' "
                        f"({model}) returned an empty response."
                    )
                usage = getattr(resp, "usage", None)
                in_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
                out_tok = int(getattr(usage, "completion_tokens", 0) or 0)
                if in_tok == 0:
                    in_tok = estimate_token_count("x" * prompt_chars)
                if out_tok == 0 and content:
                    out_tok = estimate_token_count(content)
                return LLMResult(
                    text=content,
                    provider=self.provider_name,
                    model=model,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    estimated_cost_usd=estimate_cost_usd(
                        model, in_tok, out_tok, self.capability_overrides
                    ),
                    tool_calls=parsed_tools,
                    latency_ms=int((time.monotonic() - t_start) * 1000),
                    finish_reason=getattr(choice, "finish_reason", None),
                )
            except (BadRequestError, UnprocessableEntityError) as exc:
                # Downgrade missing provider/model features (json_object or tools) transparently
                if use_json_mode or use_tools:
                    logger.info(
                        "openai_compatible_feature_downgrade",
                        provider=self.provider_name,
                        model=model,
                        had_json_mode=use_json_mode,
                        had_tools=use_tools,
                    )
                    use_json_mode = False
                    use_tools = False
                    continue
                self._breaker.record_failure()
                raise AppError(
                    status_code=502,
                    title="AI Provider Request Rejected",
                    detail=scrub_log_string(
                        f"Provider '{self.provider_name}' rejected the request."
                    ),
                ) from exc
            except (SSRFError, LLMEmptyResponseError):
                raise
            except (RateLimitError, APIConnectionError, APITimeoutError) as exc:
                headers = self._headers_from_exc(exc) if isinstance(exc, APIStatusError) else {}
                wait_sec = parse_rate_limit_wait_seconds(headers, attempt=attempt)
                logger.warning(
                    "openai_compatible_retryable_error",
                    provider=self.provider_name,
                    model=model,
                    attempt=attempt + 1,
                    wait_seconds=wait_sec,
                    error=scrub_log_string(str(exc)[:200]),
                )
                if attempt >= max_attempts - 1:
                    self._breaker.record_failure()
                    raise LLMRateLimitError(
                        f"Failed after {max_attempts} attempts: Provider Rate Limit Exceeded "
                        f"({self.provider_name}, {model})."
                    ) from exc
                if on_rate_limit_wait is not None and (
                    isinstance(exc, RateLimitError) or self.provider_name != "ollama"
                ):
                    await on_rate_limit_wait(
                        wait_sec,
                        f"waiting for provider rate limit ({wait_sec:.1f}s)",
                    )
                await asyncio.sleep(wait_sec)
            except APIStatusError as exc:
                if exc.status_code in {429, 502, 503, 504} and attempt < max_attempts - 1:
                    wait_sec = parse_rate_limit_wait_seconds(
                        self._headers_from_exc(exc), attempt=attempt
                    )
                    if on_rate_limit_wait is not None:
                        await on_rate_limit_wait(
                            wait_sec,
                            f"waiting for provider rate limit ({wait_sec:.1f}s)",
                        )
                    await asyncio.sleep(wait_sec)
                    continue
                self._breaker.record_failure()
                raise AppError(
                    status_code=502,
                    title="AI Provider Error",
                    detail=f"Provider '{self.provider_name}' returned status {exc.status_code}.",
                ) from exc
            except Exception as exc:
                self._breaker.record_failure()
                raise AppError(
                    status_code=503,
                    title="AI Provider Error",
                    detail=f"Failed to complete request against '{self.provider_name}'.",
                ) from exc

        raise AppError(status_code=503, title="AI Provider Error", detail="Exhausted retries.")

    async def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
        json_mode: bool = False,
        tools: list[dict[str, Any]] | None = None,
        on_rate_limit_wait: RateLimitWaitCallback | None = None,
    ) -> LLMResult:
        """Complete a system + user prompt via complete_chat."""
        return await self.complete_chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            tier=tier,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=json_mode,
            tools=tools,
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
        """Stream text tokens, falling back to non-streaming completion if unsupported."""
        self._breaker.ensure_closed()
        model = self.model_for(tier)
        cap = resolve_model_capability(model, self.capability_overrides)

        if not cap.supports_streaming:
            res = await self.complete(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                tier=tier,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            if res.text:
                yield res.text
            return

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        include_usage = True
        for attempt in range(3):
            await self._bucket.acquire(
                provider=self.provider_name,
                model=model,
                estimated_tokens=max(64, estimate_token_count(system_prompt + user_prompt)),
                rpm_limit=cap.rpm_limit or self._rpm_default,
                tpm_limit=cap.tpm_limit or self._tpm_default,
            )
            try:
                kwargs: dict[str, Any] = {
                    "model": model,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "stream": True,
                    "messages": messages,
                }
                if include_usage:
                    kwargs["stream_options"] = {"include_usage": True}

                stream = await self._client.chat.completions.create(**kwargs)
                async for chunk in stream:
                    choices = getattr(chunk, "choices", None) or []
                    if choices:
                        delta = getattr(choices[0].delta, "content", None)
                        if delta:
                            yield delta
                self._breaker.record_success()
                return
            except (BadRequestError, UnprocessableEntityError):
                if include_usage:
                    include_usage = False
                    continue
                res = await self.complete(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    tier=tier,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                if res.text:
                    yield res.text
                return
            except (SSRFError, LLMEmptyResponseError):
                raise
            except RateLimitError as exc:
                wait_sec = parse_rate_limit_wait_seconds(
                    self._headers_from_exc(exc), attempt=attempt
                )
                if attempt >= 2:
                    self._breaker.record_failure()
                    raise AppError(
                        status_code=503,
                        title="AI Stream Rate Limited",
                        detail=f"Streaming from '{self.provider_name}' was rate-limited.",
                    ) from exc
                await asyncio.sleep(wait_sec)
            except Exception as exc:
                self._breaker.record_failure()
                raise AppError(
                    status_code=503,
                    title="AI Stream Failed",
                    detail=f"Streaming from '{self.provider_name}' failed.",
                ) from exc


OpenAILLMProvider = OpenAICompatibleProvider


class OpenAICompatibleEmbeddingProvider:
    """OpenAI-compatible batched embedding provider with SSRF validation and retry."""

    def __init__(
        self,
        settings: Settings,
        *,
        provider_name: str = "openai",
        base_url: str | None = None,
        api_key: str | None = None,
        model_name: str | None = None,
        dimensions: int | None = None,
        http_client: httpx.AsyncClient | None = None,
        validate_url: bool = True,
    ) -> None:
        self.provider_name = provider_name
        resolved_base = (
            base_url or settings.embedding_base_url or settings.openai_base_url
        ).strip()
        resolved_key = (
            (api_key if api_key is not None else settings.embedding_api_key)
            or settings.llm_api_key
            or settings.openai_api_key
        )
        is_local = provider_name == "ollama"

        if validate_url and resolved_base:
            resolved_base = validate_llm_base_url(resolved_base, settings, resolve_dns=True)

        if not resolved_key and not resolved_base and not is_local:
            raise AppError(
                status_code=503,
                title="Embedding Key Missing",
                detail=f"API key or base URL is required when EMBEDDING_PROVIDER={provider_name}.",
            )
        self._http_client = http_client or build_ssrf_safe_async_http_client(timeout_seconds=60.0)
        self._client = AsyncOpenAI(
            api_key=resolved_key or ("ollama" if is_local else "custom"),
            base_url=resolved_base or None,
            timeout=60.0,
            max_retries=0,
            http_client=self._http_client,
        )
        self.model_name = model_name or settings.embedding_model or "text-embedding-3-small"
        self.dimensions = dimensions or resolve_embedding_dimensions(
            self.model_name, settings.embedding_dimensions
        )

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        for attempt in range(4):
            try:
                resp = await self._client.embeddings.create(model=self.model_name, input=texts)
                return [list(item.embedding) for item in resp.data]
            except RateLimitError as exc:
                if attempt >= 3:
                    raise AppError(
                        status_code=503,
                        title="Embedding Provider Rate Limited",
                        detail="Embedding provider stayed throttled after retries.",
                    ) from exc
                headers = (
                    {str(k): str(v) for k, v in exc.response.headers.items()}
                    if getattr(exc, "response", None) is not None
                    else {}
                )
                await asyncio.sleep(parse_rate_limit_wait_seconds(headers, attempt=attempt))
            except (SSRFError, LLMEmptyResponseError):
                raise
            except (APIConnectionError, APITimeoutError) as exc:
                if attempt >= 3:
                    raise AppError(
                        status_code=503,
                        title="Embedding Provider Unavailable",
                        detail="Embedding endpoint could not be reached.",
                    ) from exc
                await asyncio.sleep(0.5 * (2**attempt))
        return []


OpenAIEmbeddingProvider = OpenAICompatibleEmbeddingProvider


class VoyageEmbeddingProvider:
    """Voyage AI batched embedding provider with SSRF-safe HTTP client."""

    provider_name = "voyage"

    def __init__(self, settings: Settings, *, api_key: str | None = None) -> None:
        resolved_key = api_key or settings.voyage_api_key
        if not resolved_key:
            raise AppError(
                status_code=503,
                title="Voyage Key Missing",
                detail="VOYAGE_API_KEY is required when EMBEDDING_PROVIDER=voyage.",
            )
        self._api_key = resolved_key
        self.model_name = settings.embedding_model or "voyage-code-3"
        self.dimensions = resolve_embedding_dimensions(self.model_name, 1024)

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        async with build_ssrf_safe_async_http_client(timeout_seconds=30.0) as client:
            resp = await client.post(
                "https://api.voyageai.com/v1/embeddings",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"input": texts, "model": self.model_name},
            )
            resp.raise_for_status()
            data = resp.json()["data"]
            return [list(item["embedding"]) for item in data]
