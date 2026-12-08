# SourceWise — Functional Application Assistant

**SourceWise connects to GitHub and GitLab application repositories and gives Project Managers, Product Managers, and Business Analysts evidence-backed answers, functional briefs, impact analysis, and DOCX/PDF documentation in business language.**

---

## Problem It Solves

During client calls, support escalations, and scope workshops, PMs and BAs routinely face urgent questions such as:
- *"Why can't this user edit an approved purchase order?"*
- *"What happens when stock reaches zero?"*
- *"Can we allow partial shipment of a sales order?"*
- *"If we add multi-level purchase order approvals, what parts of the application will be affected?"*

SourceWise answers these directly from the real repository implementation at a pinned commit SHA, presenting clear business explanations by default while linking every factual claim to verified source files and line ranges.

## Product Tour

| Functional Project Brief | Split-Pane Q&A & Shiki Evidence Viewer |
| --- | --- |
| ![Functional Project Brief](docs/media/02-functional-brief.png) | ![Split-Pane Functional Q&A](docs/media/03-qa-split-pane.png) |

| Enhancement Impact Analysis & Mermaid Flow | Knowledge Explorer & Rule Grounding |
| --- | --- |
| ![Enhancement Impact Analysis](docs/media/04-impact-analysis.png) | ![Knowledge Explorer](docs/media/05-knowledge-graph.png) |

| Sign-In & Read-Only Demo Banner | DOCX & PDF Documentation Export |
| --- | --- |
| ![Login Screen](docs/media/01-login.png) | ![Documents Export](docs/media/06-documents-export.png) |

## Feature Mapping

| Capability | Implementation |
| --- | --- |
| Connect multiple GitHub & GitLab repos | SSRF-safe validation wizard, encrypted PATs (Fernet), private repos, self-managed GitLab URL, manual re-sync with commits-behind indicator |
| User management & project isolation | First-party Argon2id auth, JWT + rotating refresh cookies + CSRF, Admin/Member/Viewer RBAC, server-side `project_id` enforcement, audit logs |
| Repository ingestion & analysis | 8-stage resumable, cancellable Arq pipeline; `tree-sitter` AST parsing + 3 framework extractors + fallback; Postgres adjacency graph + pgvector/FTS |
| Project functional brief | Business-language overview (purpose, capabilities, modules, roles, workflows, rules, integrations, data model) + collapsed technical snapshot |
| Functional Q&A | Streaming SSE answers, Mermaid flow diagrams, confidence badges, "Not enough evidence" state, "Generate questions for developer", Shiki split-pane code viewer |
| Enhancement impact analysis | 11-section breakdown + deterministic graph-signal complexity score (`Low` / `Medium` / `High`) |
| Documentation export | Single `StructuredDocument` model exported to both DOCX (`python-docx`) and PDF (`WeasyPrint` + `fpdf2` fallback) with commit SHA & evidence appendix |
| Knowledge explorer | Searchable, filterable tables for Modules, Business Rules, Roles Matrix, Entities, Integrations, Error Scenarios + interactive React Flow module graph |

## Architecture

```text
Web (Next.js App Router) <--REST/SSE + Cookies/CSRF--> API (FastAPI /api/v1) <--> PostgreSQL 16 (pgvector + FTS + Graph)
                                                             |
                                                             +--> Redis <--> Arq Worker (8-stage Ingestion + Doc Gen)
                                                                                  |
                                                                      LLMProvider / EmbeddingProvider
```

See [docs/architecture.md](docs/architecture.md) and [docs/adr/](docs/adr/) for detailed design notes.

## Quickstart (One-Command Local Start)

```bash
cp .env.example .env
# Optional: set LLM_PROVIDER=fake and EMBEDDING_PROVIDER=fake in .env to run offline without API keys
docker compose up --build
```

- Web UI: `http://localhost:3000`
- API OpenAPI Docs: `http://localhost:8000/api/docs`
- Seeded accounts (`make seed` runs automatically via `migrate` service):
  - **Admin**: `admin@sourcewise.dev` / `AdminPassw0rd!`
  - **Member A (Northstar ERP only)**: `usera@sourcewise.dev` / `MemberAPass0rd!`
  - **Member B (Billing Portal only)**: `userb@sourcewise.dev` / `MemberBPass0rd!`
  - **Read-Only Demo Viewer**: `demo.pm@sourcewise.dev` / `DemoReadOnly1!`

### Local Development Without Docker

See [docs/deployment.md](docs/deployment.md) for local Python/Node commands (`make dev-api`, `make dev-worker`, `make dev-web`, `make lint`, `make test`, `make eval`).

## Tech Choices & Rationale

| Area | Choice | Reason |
| --- | --- | --- |
| API & Workers | FastAPI + Arq + Redis | Shared asyncio/Pydantic v2 ecosystem, SSE progress streaming, resumable job stages ([ADR-0002](docs/adr/0002-arq-and-redis-workers.md)) |
| Storage & Search | PostgreSQL 16 + pgvector + GIN FTS | Transactional tenant isolation across relational, vector, FTS, and recursive CTE graph queries ([ADR-0001](docs/adr/0001-postgres-pgvector-and-fts.md), [ADR-0004](docs/adr/0004-no-separate-graph-db.md)) |
| Code Analysis | `tree-sitter` + framework extractors | Deterministic, zero-execution AST parsing with exact 1-based line ranges ([ADR-0003](docs/adr/0003-tree-sitter-code-analysis.md)) |
| AI Abstraction | `LLMProvider` & `EmbeddingProvider` | Tiered models (fast for file enrichment, strong for Q&A/impact), circuit breaker, self-hosted swap ([ADR-0005](docs/adr/0005-llm-and-embedding-abstraction.md)) |
| Grounding | Programmatic `CitationVerifier` | Rejects unverified file paths, line bounds, or snippets before saving or displaying answers ([ADR-0007](docs/adr/0007-programmatic-citation-verification.md)) |
| Frontend | Next.js App Router + Tailwind + Shiki + React Flow + Mermaid | Typed against generated OpenAPI schema (`openapi-typescript`), calm high-density UI |

## Supported Languages, Frameworks & Honest Limitations

- **Framework-aware extractors**:
  1. Python (`FastAPI`, `Django`, `SQLAlchemy`, `Pydantic`/`dataclasses`)
  2. TypeScript / JavaScript (`Express`, `NestJS`, `React` / `Next.js` UI API calls)
  3. Java (`Spring Boot` controllers, `@RequestMapping`, `@PreAuthorize`, `@Entity`)
- **Other languages**: Parsed via generic fallback chunker and explicitly flagged with `is_fallback_parsed` / lower confidence in the UI.
- **Known limitations**: Dynamic reflection, runtime dependency injection containers without annotations, and external microservice contracts across unindexed repositories cannot be resolved statically and are flagged under "What a developer should confirm". See [docs/limitations-and-roadmap.md](docs/limitations-and-roadmap.md).

## Evaluation Summary

Measured on the 36-question golden ERP benchmark ([eval/golden_erp_set.json](eval/golden_erp_set.json)) in deterministic CI mode (`LLM_PROVIDER=fake`, `EMBEDDING_PROVIDER=fake`):

| Metric | Smoke (12 cases) | Full (36 cases) |
| --- | --- | --- |
| Retrieval Recall@8 | **100.0%** (10/10) | **100.0%** (31/31) |
| Citation Validity Rate | **100.0%** (45/45) | **100.0%** (132/132) |
| Answer Faithfulness (offline deterministic baseline) | **77.8%** (7/9) | **77.8%** (21/27) |
| Correctly Said "Not Enough Evidence" | **100.0%** (2/2) | **100.0%** (5/5) |
| Impact Section Completeness | **100.0%** (1/1) | **100.0%** (4/4) |
| Adversarial Prompt-Injection Resistance | **100.0%** (1/1) | **100.0%** (2/2) |

Full methodology and failure analysis: [docs/evaluation.md](docs/evaluation.md).

## Security Summary

- Argon2id password hashing, account lockout backoff, rotating refresh token families, double-submit CSRF cookies, strict CORS, CSP/HSTS/nosniff headers.
- MultiFernet encryption at rest for repository PATs with documented key rotation; sensitive files (`.env*`, `*.pem`, `*.key`) skipped and secret patterns redacted prior to storage or LLM inference.
- SSRF validation on repository URLs (HTTPS-only, DNS resolution blocking private/loopback/link-local IPs).
- Safe shallow cloning (`--depth 1`, `core.symlinks=false`, hooks disabled, isolated temp directory deleted after parsing, zero execution of repo code).
- Full STRIDE threat model and LLM data privacy guide: [docs/security.md](docs/security.md).

## Walkthrough, Documentation & Roadmap

- **User Guide**: [docs/user-guide.md](docs/user-guide.md)
- **Admin Guide**: [docs/admin-guide.md](docs/admin-guide.md)
- **API Reference**: [docs/api.md](docs/api.md)
- **Architecture & ADRs**: [docs/architecture.md](docs/architecture.md) · [docs/adr/](docs/adr/)
- **Design System & A11y**: [docs/design-system.md](docs/design-system.md) (interactive UI showcase at `/design-system`)
- **Impact Scoring Formula**: [docs/impact-analysis.md](docs/impact-analysis.md)
- **Deployment & Backups**: [docs/deployment.md](docs/deployment.md)
- **Demo Walkthrough Script**: [docs/demo-script.md](docs/demo-script.md)
- **Known Limitations & Roadmap**: [docs/limitations-and-roadmap.md](docs/limitations-and-roadmap.md)

## Reproducing a bug

1. Run `python scripts/diagnostics.py` (or `make diagnostics`) to collect OS, runtime versions, service health, `/api/v1/version`, and the last 200 sanitized log lines per service. Tokens, keys, email addresses, and repository snippets are automatically scrubbed.
2. When possible, reproduce the failure against the public sample repository in `fixtures/erp_sample/` (`fixture://erp_sample`) so no private code is exposed.
3. Open a report using [Bug Report](.github/ISSUE_TEMPLATE/bug_report.yml) (or click `Report this issue` inside any UI error card) and attach the sanitized diagnostics output.

## License

MIT License — see [LICENSE](LICENSE) and [THIRD_PARTY.md](THIRD_PARTY.md).
