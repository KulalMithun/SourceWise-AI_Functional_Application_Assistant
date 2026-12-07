# ADR-0009: Unified Structured Document Model with WeasyPrint Primary PDF Renderer

- **Status**: Accepted
- **Date**: 2026-12-07

## Context

Generated documentation (Functional Help Guide, Module Specification, Role & Permission Matrix, Business Rules Catalog, Project Overview) must export consistently to both DOCX and PDF with title pages, tables of contents, headings, tables, Mermaid diagrams, and an evidence appendix referencing the pinned commit SHA.

## Decision

Build a single Pydantic `StructuredDocument` AST in `app/docs_gen/model.py`. Render DOCX via `python-docx` and render PDF via an HTML template fed to `WeasyPrint` (deployed with Pango/Cairo in Docker/Linux CI). Encapsulate PDF rendering behind a `PdfRenderer` interface so environments lacking native WeasyPrint system libraries can fall back cleanly or report a clear configuration error rather than crashing on import.

## Consequences

- **Positive**: DOCX and PDF never diverge in content, evidence citations, or commit metadata; clean print CSS controls page breaks and headers/footers.
- **Negative**: Windows local development without GTK/Pango system packages requires Docker or a lightweight pure-Python PDF fallback (e.g., `xhtml2pdf`/`fpdf2` fallback or Playwright) when testing PDF byte output locally; documented in `docs/deployment.md`.
