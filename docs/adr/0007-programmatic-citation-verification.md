# ADR-0007: Mandatory Programmatic Citation Verification for Every Answer

- **Status**: Accepted
- **Date**: 2026-12-07

## Context

LLMs frequently hallucinate file paths, line numbers, or code snippets when synthesizing answers from large context windows. For a PM or BA on a client call, a plausible-sounding fabricated business rule destroys trust.

## Decision

Every Q&A synthesis step outputs structured citations (`file_path`, `line_start`, `line_end`, `symbol_name`, `quoted_snippet`). Before returning or persisting an answer, `CitationVerifier` reads the actual `source_files` content pinned to the project's analyzed `commit_sha`, verifies the file exists, checks line bounds, and confirms the quoted snippet (normalized for whitespace) appears within the claimed range (with ±5 line tolerance recorded). Invalid citations are stripped or flagged, confidence is downgraded (`High -> Medium -> Low`), and if zero valid citations remain for factual claims, the response transitions to the first-class `not_enough_evidence` state.

## Consequences

- **Positive**: Zero unverified code citations are presented as verified fact; confidence labels reflect actual grounding rather than LLM self-assertion.
- **Negative**: Adds a small synchronous database lookup before finalizing streamed answers (< 10ms), which is negligible relative to LLM generation time.
