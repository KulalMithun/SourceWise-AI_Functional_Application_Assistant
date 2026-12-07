"""Factory resolving configured LLMProvider and EmbeddingProvider instances."""

from app.core.config import Settings
from app.llm.anthropic_provider import AnthropicLLMProvider
from app.llm.base import CircuitBreaker, EmbeddingProvider, LLMProvider
from app.llm.fake_provider import FakeEmbeddingProvider, FakeLLMProvider
from app.llm.openai_provider import (
    OpenAIEmbeddingProvider,
    OpenAILLMProvider,
    VoyageEmbeddingProvider,
)

_shared_breaker = CircuitBreaker()


def build_llm_provider(settings: Settings) -> LLMProvider:
    """Instantiate configured LLMProvider."""
    if settings.llm_provider == "fake":
        return FakeLLMProvider()
    if settings.llm_provider == "openai":
        return OpenAILLMProvider(settings, breaker=_shared_breaker)
    return AnthropicLLMProvider(settings, breaker=_shared_breaker)


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Instantiate configured EmbeddingProvider."""
    if settings.embedding_provider == "fake":
        return FakeEmbeddingProvider(dimensions=settings.embedding_dimensions)
    if settings.embedding_provider == "voyage":
        return VoyageEmbeddingProvider(settings)
    return OpenAIEmbeddingProvider(settings)
