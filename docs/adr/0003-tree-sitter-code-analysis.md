# ADR-0003: Use tree-sitter for AST Parsing and Framework-Aware Extraction

- **Status**: Accepted
- **Date**: 2026-12-07

## Context

Fixed-size character chunking breaks functions mid-body, loses symbol boundaries, and cannot reliably extract routes, decorators/guards, ORM entities, or UI-to-API call edges. Regex-only parsers are brittle across multi-line signatures and nested blocks.

## Decision

Use `tree-sitter` with pinned language grammars (Python, TypeScript/TSX, JavaScript/JSX, Java, plus generic fallback) behind a pluggable `Extractor` interface. Framework-aware extractors inspect AST nodes for FastAPI/Django, Express/NestJS/React/Next.js, and Spring Boot.

## Consequences

- **Positive**: Deterministic, fast, zero-code-execution parsing producing exact 1-based line ranges and symbol spans; supports untrusted repository code safely.
- **Negative**: Cross-file dynamic metaprogramming or reflection cannot always be statically resolved; these edges are marked with lower confidence or omitted rather than guessed.
