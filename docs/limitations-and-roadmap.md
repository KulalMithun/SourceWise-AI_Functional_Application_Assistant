# Limitations and Roadmap

This document states the supported language extractors, known static-analysis boundaries, and planned features. It is written for users, administrators, and reviewers.

## Honest Scope and Known Limitations

1. **Framework-Aware Extractors (3 Stacks)**: Full route, guard, entity, and UI-to-API extraction covers **Python (FastAPI / Django)**, **TypeScript / JavaScript (Express / NestJS / React / Next.js)**, and **Java (Spring Boot)**. Other languages (Go, Ruby, C#, PHP, etc.) use the generic fallback path and are explicitly tagged as lower confidence.
2. **Static Analysis Boundaries**: Dynamic runtime metaprogramming, reflection, or feature flags stored exclusively in external configuration databases cannot be inferred from repository source alone and are surfaced under *"What a developer should confirm"*.
3. **Cross-Repository Microservices**: SourceWise analyzes each connected repository independently; cross-repo HTTP/message-bus calls to unindexed repositories are identified as external integrations rather than traced into the target codebase.
4. **PDF Rendering on Windows Host**: Docker/Linux environments render HTML-to-PDF via `WeasyPrint` (Pango/Cairo). On Windows hosts lacking native GTK/Pango shared libraries, `WeasyPrintPdfRenderer` falls back cleanly to `fpdf2` so PDF downloads remain functional.

## Roadmap

1. **Diff-Based Incremental Re-Sync**: Compare `git diff` between `analyzed_commit_sha` and `HEAD` to re-index only modified files and produce a *"What changed functionally"* release summary.
2. **Domain Glossary**: Auto-extracted business term definitions linked to domain entities and enums.
3. **Additional Extractors**: Go (`net/http`, Gin), .NET (`ASP.NET Core`), and Ruby on Rails extractors via the `CodeExtractor` plugin interface.
