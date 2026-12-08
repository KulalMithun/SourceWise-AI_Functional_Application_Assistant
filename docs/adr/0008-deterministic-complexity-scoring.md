# ADR-0008: Deterministic Graph-Signal Formula for Enhancement Impact Complexity

- **Status**: Accepted
- **Date**: 2026-12-07

## Context

Asking an LLM to directly label an enhancement as Low/Medium/High complexity produces inconsistent, non-reproducible scores across runs.

## Decision

Compute `indicative_complexity` (`Low` / `Medium` / `High`) deterministically from five static and graph signals gathered for the proposed change:
1. Distinct files touched (`files_touched`)
2. Architectural layers crossed (`layers_crossed`: UI, API/Route, Service, Data/ORM, Integration)
3. Database schema / entity impact (`schema_changes` boolean)
4. Downstream dependent count from `graph_edges` (`dependent_count`)
5. Automated test coverage presence (`has_tests_for_area` boolean)

Each signal maps to bounded points (0 to 100 total, documented in `docs/impact-analysis.md`). The LLM explains the score and fills in the business-language sections, but cannot alter the computed complexity score or label.

## Consequences

- **Positive**: Reproducible, auditable complexity ratings; reviewers and PMs can inspect the exact signal breakdown behind every Low/Medium/High badge.
- **Negative**: Accuracy depends on the completeness of parsed graph edges; missing test-file heuristics conservatively add uncertainty points rather than falsely assuming coverage.
