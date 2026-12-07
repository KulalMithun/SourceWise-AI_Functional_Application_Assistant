# ADR-0005: Abstract LLM and Embedding Providers Behind Strict Interfaces with Model Tiering

- **Status**: Accepted
- **Date**: 2026-12-07

## Context

Bulk file summarization during ingestion is cost- and latency-sensitive, whereas functional Q&A synthesis and enhancement impact analysis require stronger reasoning. Enterprise users may also need to switch between Anthropic Claude, OpenAI, or a self-hosted OpenAI-compatible model for data residency, and CI/tests require deterministic fake providers.

## Decision

Define `LLMProvider` and `EmbeddingProvider` protocols in `app/llm/base.py` with `ModelTier` (`FAST` vs `STRONG`), structured JSON schema validation with one repair pass + backoff retry, circuit-breaker protection, and token/cost accounting. Provide `AnthropicLLMProvider`, `OpenAILLMProvider` (supports custom `base_url`), `VoyageEmbeddingProvider`, `OpenAIEmbeddingProvider`, and deterministic `FakeLLMProvider`/`FakeEmbeddingProvider`.

## Consequences

- **Positive**: Complete testability without network calls; zero vendor lock-in; strict prompt-version and cost tracking across all providers.
- **Negative**: Provider-specific prompt caching headers are handled optionally inside the concrete provider adapter rather than exposed in the domain layer.
