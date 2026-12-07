"""OpenAI and OpenAI-compatible (self-hosted) LLM and Embedding providers + Voyage embeddings."""

from collections.abc import AsyncIterator

import httpx
from openai import AsyncOpenAI

from app.core.config import Settings
from app.core.exceptions import AppError
from app.llm.base import CircuitBreaker, LLMResult, ModelTier, estimate_cost_usd


class OpenAILLMProvider:
    """OpenAI or self-hosted OpenAI-compatible LLM adapter."""

    provider_name = "openai"

    def __init__(self, settings: Settings, breaker: CircuitBreaker | None = None) -> None:
        if not settings.openai_api_key and not settings.openai_base_url:
            raise AppError(
                status_code=503,
                title="OpenAI Key Not Configured",
                detail="OPENAI_API_KEY (or OPENAI_BASE_URL for self-hosted models) is required.",
            )
        self._client = AsyncOpenAI(
            api_key=settings.openai_api_key or "self-hosted",
            base_url=settings.openai_base_url or None,
            timeout=60.0,
        )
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
        try:
            resp = await self._client.chat.completions.create(
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            self._breaker.record_success()
            content = resp.choices[0].message.content or ""
            in_tok = int(getattr(resp.usage, "prompt_tokens", 0) or 0)
            out_tok = int(getattr(resp.usage, "completion_tokens", 0) or 0)
            return LLMResult(
                text=content,
                provider=self.provider_name,
                model=model,
                input_tokens=in_tok,
                output_tokens=out_tok,
                estimated_cost_usd=estimate_cost_usd(model, in_tok, out_tok),
            )
        except Exception as exc:
            self._breaker.record_failure()
            raise AppError(
                status_code=503,
                title="OpenAI Provider Error",
                detail="Failed to complete OpenAI-compatible inference request.",
            ) from exc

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
            stream = await self._client.chat.completions.create(
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            async for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield delta
            self._breaker.record_success()
        except Exception as exc:
            self._breaker.record_failure()
            raise AppError(
                status_code=503,
                title="OpenAI Stream Failed",
                detail="Streaming from OpenAI-compatible endpoint failed.",
            ) from exc


class OpenAIEmbeddingProvider:
    """OpenAI batched embedding provider."""

    provider_name = "openai"

    def __init__(self, settings: Settings) -> None:
        if not settings.openai_api_key and not settings.openai_base_url:
            raise AppError(
                status_code=503,
                title="Embedding Key Missing",
                detail="OPENAI_API_KEY is required when EMBEDDING_PROVIDER=openai.",
            )
        self._client = AsyncOpenAI(
            api_key=settings.openai_api_key or "self-hosted",
            base_url=settings.openai_base_url or None,
            timeout=60.0,
        )
        self.model_name = settings.embedding_model

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        resp = await self._client.embeddings.create(model=self.model_name, input=texts)
        return [list(item.embedding) for item in resp.data]


class VoyageEmbeddingProvider:
    """Voyage AI batched embedding provider."""

    provider_name = "voyage"

    def __init__(self, settings: Settings) -> None:
        if not settings.voyage_api_key:
            raise AppError(
                status_code=503,
                title="Voyage Key Missing",
                detail="VOYAGE_API_KEY is required when EMBEDDING_PROVIDER=voyage.",
            )
        self._api_key = settings.voyage_api_key
        self.model_name = settings.embedding_model or "voyage-code-3"

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.voyageai.com/v1/embeddings",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"input": texts, "model": self.model_name},
            )
            resp.raise_for_status()
            data = resp.json()["data"]
            return [list(item["embedding"]) for item in data]
