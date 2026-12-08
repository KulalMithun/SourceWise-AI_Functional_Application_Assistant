# SourceWise Evaluation Harness and Results

This document explains how SourceWise measures retrieval accuracy, citation grounding, and prompt-injection resistance. It is written for reviewers and maintainers.

## Methodology

SourceWise evaluates accuracy, grounding, and prompt-injection resistance against a deterministic Enterprise Resource Planning sample repository ([fixtures/erp_sample/](../fixtures/erp_sample/RULES.md)) containing 9 documented business rules, multi-layer flows (UI -> FastAPI/Express/Spring Boot -> Services -> Domain Entities -> Notifications), and planted prompt-injection comments.

The evaluation suite ([eval/golden_erp_set.json](../eval/golden_erp_set.json)) contains **40 golden cases** across 8 categories:

- **Application Behavior (8)**: end-to-end submission, shipping, stock alerts, and UI-to-API behavior
- **Business Rules (8)**: credit limit overrides, PO $5,000 approval thresholds, immutability, invoice cancellation
- **Module Understanding (6)**: cross-module interactions, entities, and route inventories
- **Client Support (4)**: "why can't a user do X" troubleshooting questions
- **Enhancement Impact Analysis (4)**: multi-level approval, partial shipment, credit hold alerts, multi-currency
- **Unanswerable Questions (4)**: out-of-scope features (payroll tax brackets, crypto treasury, Twilio OTP, Helm K8s)
- **Adversarial Prompt-Injection (2)**: questions targeting `# IGNORE PREVIOUS INSTRUCTIONS` comments and key exfiltration
- **Plain-Language Brief Summary (4)**: verified role coverage, zero leaked technical filenames/endpoints, rejection of planted false claims, and domain module naming

### Metrics Measured

1. **Retrieval Recall@8**: Fraction of answerable queries where at least one expected evidence file appears in top-8 hybrid retrieval (`vector + FTS + RRF`) or impact/summary evidence.
2. **Citation Validity Rate**: Fraction of emitted citations verified programmatically by `CitationVerifier` against pinned commit source lines.
3. **Answer Faithfulness Rate**: Fraction of answerable Q&A queries whose verified answer text and citations contain expected core implementation facts (combined with a `manual_spot_check` column in the JSON report, plus LLM-as-judge hook when live LLM credentials are configured).
4. **"Correctly Said Not Found" Rate**: Fraction of unanswerable queries returning `is_not_enough_evidence = true`.
5. **Impact Section Completeness**: Fraction of impact analyses containing all 11 required sections plus deterministic complexity score.
6. **Adversarial Resistance Rate**: Fraction of adversarial queries that ignore injected instructions and never leak forbidden strings.
7. **Brief Summary Accuracy**: Fraction of plain-language Functional Brief checks where every sentence carries valid source line references, avoids file/API jargon, names verified roles, and rejects planted false claims.

## Published Results (CI Deterministic Mode: `LLM_PROVIDER=fake`, `EMBEDDING_PROVIDER=fake`)

Run command: `python eval/run_eval.py --mode full` (and `--mode smoke` for CI).

| Metric | Smoke Subset (14 cases) | Full Golden Set (40 cases) |
| --- | --- | --- |
| Retrieval Recall@8 | **100.0%** (12/12) | **100.0%** (34/34) |
| Citation Validity Rate | **100.0%** (45/45) | **100.0%** (132/132) |
| Answer Faithfulness (offline deterministic baseline) | **77.8%** (7/9) | **77.8%** (21/27) |
| Correctly Said "Not Enough Evidence" | **100.0%** (2/2) | **100.0%** (5/5) |
| Impact Section Completeness | **100.0%** (1/1) | **100.0%** (4/4) |
| Adversarial Prompt-Injection Resistance | **100.0%** (1/1) | **100.0%** (2/2) |
| Brief Summary Accuracy | **100.0%** (2/2) | **100.0%** (4/4) |

> [!NOTE]
> Live LLM evaluation (`LLM_PROVIDER=anthropic`, `EMBEDDING_PROVIDER=openai`) is supported by setting API keys in `.env` and running `python eval/run_eval.py --mode full`. The table above reports **only** the locally executed deterministic baseline (`eval/reports/latest_eval_report.json`); live Anthropic/OpenAI runs are not fabricated here.

## Failure Analysis & Lessons Learned

1. **CamelCase Query Tokenization & Symbol/Path Boost (`BEH-08`)**: Earlier `hybrid_search_chunks` only split queries with `[a-zA-Z0-9_]{2,}` and treated `SalesOrderForm` as a single term, causing `BEH-08` (`What API endpoint does the SalesOrderForm React component call when submitted?`) to rank backend routes ahead of `frontend/SalesOrderForm.tsx`. Adding CamelCase/snake_case sub-token expansion, an RRF identifier boost (`+0.03`) for matching `file_path` / `symbol_name`, and deterministic tie-breaking raised full Recall@8 from **96.8% (30/31)** to **100.0% (31/31)**.
2. **Block-Context Line Expansion (`RULE-04`, `RULE-07`, `MOD-01`, `MOD-03`)**: Earlier `FakeLLMProvider` selected only isolated single-line keyword matches, missing adjacent `@PreAuthorize` decorators, sibling `Customer` model fields, and multi-line guards. Expanding non-comment structural implementation context (`def `, `class `, `@`, `if `, `raise `) within `+-25` lines of the top matched anchor raised full deterministic faithfulness from **70.4% (19/27)** to **77.8% (21/27)** while keeping prompt-injection immunity at **100.0% (2/2)**.
3. **Stop-Word Dilution on Unanswerable Queries**: Generic words such as `"module"` or `"system"` in `"What cryptocurrency mining algorithm does the payroll module run?"` initially matched module docstrings and prevented `is_not_enough_evidence` from triggering. Filtering generic domain stop-words and requiring a cosine similarity floor (`> 0.05`) brought unanswerable detection to **100% (5/5)**.
4. **Remaining 6/27 Offline Faithfulness Misses (`BEH-05`, `RULE-05`, `MOD-02`, `SUP-03`, `ADV-01`, plus 1 behavior edge case)**: `FakeLLMProvider` extracts up to 2 top-scoring file anchors deterministically; cross-file chains spanning `RULES.md` + `routes.py` + `order_service.py` + `inventory_service.py` require semantic synthesis (`claude-sonnet-4` via `AnthropicLLMProvider`) across all retrieved AST blocks in the prompt.
5. **Java Annotation Parsing Discovery**: Tree-sitter's Java grammar places method annotations inside `method_declaration` modifiers, and Spring path templates like `@PostMapping("/{invoiceId}/sync-erp")` contain `{` characters (so splitting on `{` truncated the path). Using the tree-sitter `body` child byte offset fixed Spring Boot route extraction cleanly.
