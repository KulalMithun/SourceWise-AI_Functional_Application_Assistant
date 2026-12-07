# ADR-0004: Model the Code & Knowledge Graph in PostgreSQL Adjacency Tables

- **Status**: Accepted
- **Date**: 2026-07-12

## Context

Q&A retrieval and impact analysis require traversing relationships (UI component -> API call -> route -> controller/handler -> service -> entity, plus module imports and permission guards). Adding Neo4j or another graph database would increase operational complexity and duplicate tenant-isolation enforcement.

## Decision

Store graph edges (`source_node_id`, `target_node_id`, `edge_type`, `project_id`, `confidence`, `evidence_file_id`, `line_start`, `line_end`) in a PostgreSQL `graph_edges` table indexed on `(project_id, source_node_id)` and `(project_id, target_node_id)` and traverse multi-hop paths using bounded `WITH RECURSIVE` CTEs.

## Consequences

- **Positive**: Zero additional infrastructure; atomic replacement/cleanup per project; recursive CTEs easily enforce hop limits (`depth <= 4`) and tenant filtering.
- **Negative**: Very deep unconstrained graph analytics would be slower than an in-memory graph engine, which is mitigated by bounding traversal depth in Q&A and impact analysis.
