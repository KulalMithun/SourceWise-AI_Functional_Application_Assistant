# SourceWise Walkthrough Video Script (2–3 Minutes)

## 0:00 – 0:25 | Login & Tenant Access Overview
- Show `/login` with the seeded read-only demo notice.
- Log in first as **User A** (`usera@sourcewise.dev`) and show that `/projects` displays **only** `Northstar ERP`, proving server-side tenant isolation.
- Switch to **Admin** (`admin@sourcewise.dev`) to show full project visibility and **Admin & Access** (`/admin`) user-to-project mapping + LLM cost metrics.

## 0:25 – 0:55 | Connecting a Repository & Live Ingestion
- Click **Connect repository**, enter repository URL and read-only PAT (pointing out exact minimum GitHub/GitLab scopes and SSRF validation).
- Click **Validate connection** -> confirm `"Read access verified... default branch is main"`.
- Click **Connect & Start Ingestion** and watch the 8-stage SSE progress list (`validate_repo` -> `shallow_clone` -> `filter_files` -> `parse_ast` -> `build_graph` -> `llm_enrichment` -> `embed_and_index` -> `mark_ready`).

## 0:55 – 1:20 | Functional Project Brief
- Open the project's **Functional Brief** (`/projects/[id]`).
- Highlight business-language modules, roles, rules, and data entities, and expand the collapsed **Technical snapshot** accordion at the bottom.

## 1:20 – 2:05 | Functional Q&A + Shiki Evidence Viewer
- Open **Functional Q&A** (`/projects/[id]/qa`).
- Ask: *"Can we allow partial shipment of a sales order?"* -> show Confidence badge, Mermaid flow diagram, rules, and verified citations. Click a citation to highlight exact lines in the **Shiki Code Viewer** on the right.
- Ask an out-of-scope question (*"What payroll tax brackets does HR calculate?"*) -> show the **Not enough evidence** state rather than hallucinating.

## 2:05 – 2:45 | Enhancement Impact Analysis & DOCX/PDF Export
- Open **Impact Analysis** (`/projects/[id]/impact`) and submit *"Allow a purchase order to have multiple approval levels instead of one"* -> show the 11 structured sections and deterministic graph-computed complexity breakdown.
- Open **Documents** (`/projects/[id]/documents`), generate a **Functional Help Guide**, and download both `.docx` and `.pdf`.
- Finish on **Knowledge Explorer** (`/projects/[id]/knowledge`) showing the interactive **Module Dependency Graph**.
