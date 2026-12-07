# ADR-0001: Use PostgreSQL 16 with pgvector and Built-in FTS Instead of Separate Vector Store

- **Status**: Accepted
- **Date**: 2026-12-07

## Context

SourceWise requires hybrid retrieval over AST-level code chunks (both semantic vector similarity and exact symbol/identifier keyword matching) alongside strict multi-tenant isolation (`project_id`) and ACID consistency with ingestion runs, knowledge items, and RBAC memberships.

## Decision

Store vector embeddings (`pgvector` `vector(1536)` with HNSW index) and full-text search vectors (`tsvector` with GIN index) in PostgreSQL 16 inside the same `chunks` table that holds `project_id` and foreign keys to `source_files` and `ingestion_runs`.

## Consequences

- **Positive**: Tenant isolation (`WHERE project_id = :pid`) is enforced transactionally in SQL across both vector and keyword queries; no cross-store sync drift when deleting a project or replacing an ingestion index; single database backup/restore boundary.
- **Negative**: Scaling beyond tens of millions of chunks in a single instance requires partitioning by `project_id` or read replicas, which is straightforward in PostgreSQL 16.
