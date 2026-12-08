# User Guide

This guide explains how Project Managers and Business Analysts connect repositories, read project briefs, ask functional questions, run impact analysis, and export documentation.

## 1. Connecting a Repository

1. Open **Projects** and click **Connect repository**.
2. Select **GitHub** or **GitLab** (for self-managed GitLab, enter your instance base URL such as `https://gitlab.company.com`).
3. Enter the HTTPS repository URL, optional branch (defaults to the repository's default branch), and a read-only Personal Access Token:
   - **GitHub Fine-grained PAT**: `Contents: Read-only` + `Metadata: Read-only`.
   - **GitLab PAT**: `read_repository` + `read_api`.
4. Click **Validate connection** to verify read access and inspect the detected default branch and approximate repository size before clicking **Connect & Start Ingestion**.

## 2. Reading the Project Functional Brief

Click any ready project card to open its **Functional Brief**:
- Summarizes application purpose, business capabilities, modules, user roles, key workflows, business rules, data entities, and external integrations in plain business terms.
- Click any `file:L12` evidence chip to jump straight to the exact source lines in the read-only code viewer.
- Technical details (languages, frameworks, indexed file count, commit SHA) live inside the collapsed **Technical snapshot** section at the bottom.

## 3. Functional Q&A (Split-Pane)

- Ask questions in plain business language (e.g., *"Why can't a procurement officer approve a $10,000 purchase order?"* or *"Explain the order-to-cash flow"*).
- Each answer displays a **Confidence badge** (`High`, `Medium`, or `Low`), a step-by-step flow with a Mermaid diagram, applicable rules, and **Verified evidence** badges.
- Click any citation badge on the left to highlight the exact lines in the **Shiki Code Viewer** on the right and open the GitHub/GitLab permalink pinned to the analyzed commit.
- If the codebase lacks verified evidence, SourceWise displays a distinct **Not enough evidence** banner rather than guessing.
- Click **Generate questions for the developer** to turn low-confidence gaps into concrete developer check items.

## 4. Enhancement Impact Analysis

Open **Impact Analysis**, describe a proposed client change (e.g., *"Allow partial shipment of a sales order"*), and click **Analyze Impact** to review all 11 impact sections plus the deterministic `Low / Medium / High` complexity breakdown.

## 5. Exporting Documentation (DOCX & PDF)

Open **Documents**, pick a template (`Functional Help Guide`, `Module Specification`, `Role & Permission Matrix`, `Business Rules Catalog`, or `Project Overview`), optionally narrow to a specific module in the prompt, and download either `.docx` or `.pdf` with a title page, table of contents, diagrams, commit SHA footer, and evidence appendix.

## 6. Knowledge Explorer

Use **Knowledge Explorer** to search and filter extracted Modules, Business Rules, Roles & Permissions, Entities, Integrations, and the interactive **Module Dependency Graph** (`Ctrl+K` / `Cmd+K` opens quick navigation from anywhere).

## 7. Password Recovery

1. On the sign-in screen (`/login`), select **Forgot password?** to open `/forgot-password`.
2. Enter your work email and submit. For privacy, the confirmation banner does not reveal whether an email is registered.
3. Open the one-time reset link sent to your inbox (valid for 30 minutes) to set a new password that meets the complexity rules (`10+` characters, mixed case, number or symbol, not matching your email).
4. Completing a reset signs out all active browser sessions across devices and clears temporary login lockouts. The seeded read-only demo account (`demo.pm@sourcewise.dev`) cannot have its password changed or reset.
