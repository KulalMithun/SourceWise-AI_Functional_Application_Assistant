# Third-Party Licenses

SourceWise builds on the open-source libraries listed below.

## Backend (`apps/api`)

| Package | License | Purpose |
| --- | --- | --- |
| FastAPI | MIT | Web framework & OpenAPI schema |
| Pydantic / pydantic-settings | MIT | Request/output schema validation & 12-factor config |
| SQLAlchemy | MIT | Async ORM & PostgreSQL dialect support |
| asyncpg | Apache-2.0 | Async PostgreSQL driver |
| pgvector | PostgreSQL / MIT | Vector similarity column & HNSW operator support |
| Alembic | MIT | Database schema migrations |
| Arq / redis-py | MIT | Async background worker queue & pub/sub |
| argon2-cffi | MIT | Argon2id password hashing |
| PyJWT / cryptography | MIT / Apache-2.0 | JWT signing and MultiFernet envelope encryption |
| tree-sitter & language grammars | MIT | Multi-language AST parsing |
| anthropic / openai | MIT / Apache-2.0 | Official LLM & embedding provider SDKs |
| python-docx | MIT | DOCX report generation |
| WeasyPrint / fpdf2 | BSD-3-Clause / LGPL-3.0 | HTML-to-PDF rendering & pure-Python fallback |
| DejaVu Fonts (`DejaVuSans`, `DejaVuSansMono`) | Bitstream Vera / Arev permissive license | Bundled cross-platform DOCX and PDF typography |
| structlog | MIT / Apache-2.0 | Structured JSON logging |
| pytest / ruff / mypy | MIT | Testing, linting, formatting, and static type checking |

## Frontend (`apps/web`)

| Package | License | Purpose |
| --- | --- | --- |
| Next.js / React | MIT | Web application framework |
| Tailwind CSS | MIT | Utility CSS & design system tokens |
| TanStack Query | MIT | Server-state caching & mutations |
| @xyflow/react | MIT | Interactive module dependency graph |
| mermaid | MIT | Flowchart diagram rendering |
| shiki | MIT | Read-only syntax-highlighted code viewer |
| lucide-react | ISC | Monochrome UI icons |
| @fontsource/inter & @fontsource/jetbrains-mono | SIL OFL 1.1 | Self-hosted UI & monospace fonts |
| Vitest / Testing Library / Playwright / axe-core | MIT / Apache-2.0 / MPL-2.0 | Component tests, E2E tests, and WCAG accessibility audits |
