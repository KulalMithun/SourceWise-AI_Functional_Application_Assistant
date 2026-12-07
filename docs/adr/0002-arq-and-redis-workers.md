# ADR-0002: Use Redis + Arq for Async Ingestion and Document Generation Jobs

- **Status**: Accepted
- **Date**: 2026-12-07

## Context

Repository ingestion (cloning, tree-sitter parsing, graph construction, LLM summarization, batched embeddings) and document export (DOCX/PDF rendering) can take seconds to minutes. Requests must return immediately, survive worker restarts, support cancellation, retries with backoff, and stream live progress over SSE.

## Decision

Use Redis as the broker/pub-sub backend and Arq (asyncio-native task queue) for worker execution, publishing stage progress updates to Redis Pub/Sub channels consumed by FastAPI SSE endpoints, while persisting authoritative stage status and timings in PostgreSQL (`ingestion_runs`, `ingestion_stages`).

## Consequences

- **Positive**: Shares the asyncio/SQLAlchemy/Pydantic ecosystem with FastAPI; lightweight single worker container; clean cancellation flag checks in Redis + Postgres.
- **Negative**: Requires a stuck-job reaper for workers killed mid-flight (`SIGKILL`), which we implement as an Arq cron job checking stale heartbeats.
