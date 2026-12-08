# SourceWise Walkthrough Script (2 to 3 Minutes)

This script guides a live walkthrough of SourceWise for reviewers, Project Managers, and Business Analysts.

## 0:00 to 0:25 | Login and tenant access overview

- Show `/login` with the seeded read-only demo notice.
- Log in first as **User A** (`usera@sourcewise.dev`) and show that `/projects` displays only `Northstar ERP`, proving server-side tenant isolation.
- Switch to **Admin** (`admin@sourcewise.dev`) to show full project visibility and **Admin & Access** (`/admin`) user-to-project mapping plus LLM cost metrics.

## 0:25 to 0:55 | Connecting a repository and live ingestion

- Click **Connect repository**, enter the repository URL and read-only PAT (pointing out exact minimum GitHub/GitLab scopes and SSRF validation).
- Click **Validate connection** and confirm `"Read access verified... default branch is main"`.
- Click **Connect & Start Ingestion** and watch the 8-stage SSE progress list (`validate_repo`, `shallow_clone`, `filter_files`, `parse_ast`, `build_graph`, `llm_enrichment`, `embed_and_index`, `mark_ready`).

## 0:55 to 1:20 | Functional project brief

- Open the project's **Functional Brief** (`/projects/[id]`).
- Highlight business-language modules, roles, rules, and data entities, and expand the collapsed **Technical snapshot** accordion at the bottom.

## 1:20 to 2:05 | Functional Q&A and Shiki evidence viewer

- Open **Functional Q&A** (`/projects/[id]/qa`).
- Ask: *"Can we allow partial shipment of a sales order?"* and show the Confidence badge, Mermaid flow diagram, rules, and verified citations. Click a citation to highlight exact lines in the **Shiki Code Viewer** on the right.
- Ask an out-of-scope question (*"What payroll tax brackets does HR calculate?"*) to show the **Not enough evidence** state rather than guessing.

## 2:05 to 2:45 | Enhancement impact analysis and DOCX/PDF export

- Open **Impact Analysis** (`/projects/[id]/impact`) and submit *"Allow a purchase order to have multiple approval levels instead of one"* to show the 11 structured sections, Mermaid impact flow, and deterministic graph-computed complexity breakdown.
- Open **Documents** (`/projects/[id]/documents`), generate a **Functional Help Guide**, and download both `.docx` and `.pdf`.
- Finish on **Knowledge Explorer** (`/projects/[id]/knowledge`) showing the interactive **Module Dependency Graph**.
