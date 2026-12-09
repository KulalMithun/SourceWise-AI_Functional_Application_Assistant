# Architecture

This document describes the system layout, dependency direction, and core runtime flows of SourceWise. It is written for engineers and technical reviewers.

## System Overview

SourceWise is structured as a modular monolith with strict dependency direction (`api -> services -> repositories/domain`) and clean interfaces for Git providers, LLM inference, embeddings, and PDF rendering.

```text
+--------------------+      REST + SSE       +-----------------------+
|   Next.js Web UI   | <===================> |     FastAPI API       |
|  (App Router, TS)  |   Cookies + CSRF      |  (/api/v1, RFC 7807)  |
+--------------------+                       +-----------+-----------+
                                                         |
                       +---------------------------------+---------------------------------+
                       |                                                                   |
                       v                                                                   v
        +-----------------------------+                                     +-----------------------------+
        |   PostgreSQL 16 + pgvector  |                                     |       Redis + Arq Worker    |
        | - Relational + RBAC tables  |                                     | - 8-stage Ingestion Run     |
        | - HNSW vector index         | <=================================> | - DOCX/PDF Document Export  |
        | - GIN tsvector FTS index    |                                     | - Stuck-job Reaper Cron     |
        | - Recursive CTE Graph Edges |                                     +--------------+--------------+
        +-----------------------------+                                                    |
                                                                                           v
                                                                            +-----------------------------+
                                                                            |  LLM & Embedding Providers  |
                                                                            |  (Anthropic/OpenAI-compat/  |
                                                                            |   Local Embeddings)         |
                                                                            +-----------------------------+
```

## 8-Stage Ingestion Pipeline

Each ingestion run creates an `IngestionRun` and 8 `IngestionStage` records in PostgreSQL:

1. **`validate_repo`**: Runs SSRF checks (HTTPS scheme, host allow-list, DNS resolution blocking private/loopback/link-local IPs).
2. **`shallow_clone`**: Executes `git clone --depth 1 --single-branch --no-recurse-submodules` with `core.symlinks=false` and hooks disabled into an isolated temp directory, recording `commit_sha`. Temp directory is always deleted in `finally`.
3. **`filter_files`**: Drops `node_modules`, `vendor`, `dist`, lockfiles, binaries, `.env*`/key files, enforces size/file caps, detects monorepo sub-apps, and scrubs secret patterns.
4. **`parse_ast`**: Runs `tree-sitter` parsers and framework-aware extractors (`FastAPI/Django`, `Express/NestJS/React`, `Spring Boot`, plus generic fallback), producing `SourceFile`, `Symbol`, and AST-bounded `Chunk` rows.
5. **`build_graph`**: Builds `graph_edges` connecting modules, files, routes, handlers, permission guards, services, entities, and UI API calls.
6. **`llm_enrichment`**: Uses the configured bulk model (`LLM_FAST_MODEL`) budgeted to the model's context window for per-file functional summaries and structured knowledge extraction (`Module`, `BusinessRule`, `Validation`, `Role`, `Permission`, `Entity`, `Integration`, `ErrorScenario`) with native JSON mode or Pydantic repair fallback and mandatory line-range evidence checks.
7. **`plain_language_summary`**: Uses the answer model (`LLM_STRONG_MODEL`) to produce a verified plain-language executive summary grounded in source line evidence.
8. **`embed_and_index`**: Batches embeddings (32 chunks per batch) via `EmbeddingProvider` (defaulting to `LocalEmbeddingProvider` `local-code-384`), stores the active embedding model name and dimension on the project, updates PostgreSQL `tsvector` (`search_tsv`), and forces re-embedding if the embedding model changed.
9. **`mark_ready`**: Updates project `analyzed_commit_sha`, `analyzed_at`, `module_count`, `rule_count`, and marks status `ready`.

All stages support idempotency keys, cancellation (`cancel_requested`), shared Redis RPM/TPM token-bucket pacing with `Retry-After` backoff (surfacing `"waiting for provider rate limit"` in ingestion progress events), optional fallback providers, and resuming from incomplete stages.

## Retrieval, Q&A Agent, and Citation Verification

1. **Classification**: Classifies the question (`behavior`, `business_rule`, `module_understanding`, `client_support`, `enhancement_impact`).
2. **Hybrid Retrieval**: Runs cosine similarity (`pgvector`) and `ts_rank_cd` (`tsvector` GIN) filtered strictly by `WHERE project_id = :pid`, fused via Reciprocal Rank Fusion (`k = 60`).
3. **Graph Expansion**: Traverses outgoing/incoming `graph_edges` via bounded recursive CTEs (`depth <= 3`).
4. **Synthesis & Repair**: Prompts the `STRONG` model with `<untrusted_repo_data>` tags and validates JSON output with one repair pass.
5. **Citation Verification**: `CitationVerifier` reads `source_files` at the pinned commit, verifies file path, line bounds, and normalized snippet match (±5 line tolerance). Any unverified citation is rejected, confidence is downgraded, and if zero valid citations remain, the response enters the first-class `is_not_enough_evidence` state.

## Failure Modes & Graceful Degradation

- **LLM outage / circuit breaker open**: Returns HTTP `503` on new Q&A/Impact calls while Project Brief, Knowledge Explorer, Dependency Graph, and Code Viewer continue operating normally from PostgreSQL.
- **Worker crash (`SIGKILL`)**: `reap_stuck_jobs` cron marks runs with stale heartbeats (>15 min) as `failed` so users can retry and resume from completed stages.
- **Invalid/huge/empty repo**: Fails immediately with RFC 7807 Problem Details without leaving orphaned temp files.

## Adding a New Framework Extractor

Implement the `CodeExtractor` protocol in `apps/api/app/analysis/base.py` (`supports(...)` and `extract(...)`) and register your extractor before `GenericFallbackExtractor()` in `_EXTRACTOR_REGISTRY` inside `apps/api/app/analysis/extractors.py`.
