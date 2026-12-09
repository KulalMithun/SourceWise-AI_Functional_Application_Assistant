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

## Published Results & Provider Comparison

The evaluation runner (`eval/run_eval.py`) accepts `--provider`, `--model`, `--fast-model`, `--embedding-provider`, and `--compare` flags to benchmark any configured preset or model against the 40-case golden suite.

Run commands executed locally:

```bash
python eval/run_eval.py --mode full --provider fake --embedding-provider fake
python eval/run_eval.py --mode full --provider fake --embedding-provider local
```

| Provider | Answer model | Embedding | Citation validity | Faithfulness | Not-found accuracy | Impact completeness | Avg latency (ms) | Cost (USD) | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fake` | `fake-strong` | `local:local-code-384` | **100.0%** | **77.8%** (21/27) | **100.0%** (5/5) | **100.0%** (4/4) | `47.5` | `$0.0000` | Measured offline default (`eval/reports/eval_local_embed.json`) |
| `fake` | `fake-strong` | `fake:fake-hash-1536` | **100.0%** | **77.8%** (21/27) | **100.0%** (5/5) | **100.0%** (4/4) | `80.5` | `$0.0000` | Measured CI deterministic baseline (`eval/reports/latest_eval_report.json`) |
| `groq` (free tier) | `llama-3.3-70b-versatile` | `local:local-code-384` | Not measured locally | Not measured locally | Not measured locally | Not measured locally | Not measured locally | `$0.0000` (free tier) | Requires `GROQ_API_KEY` in environment; subject to 30 RPM / 12k TPM throttling |
| `anthropic` | `claude-sonnet-4-20250514` | `local:local-code-384` | Not measured locally | Not measured locally | Not measured locally | Not measured locally | Not measured locally | Usage billed | Requires `ANTHROPIC_API_KEY` in environment |

To run the live Groq free-tier vs. Anthropic comparison locally with your own keys:

```bash
python eval/run_eval.py --mode full --embedding-provider local --compare groq:llama-3.3-70b-versatile --compare anthropic:claude-sonnet-4-20250514
```

> [!NOTE]
> Only configurations executed in this environment (`fake` LLM with `fake-hash-1536` and `local-code-384` embeddings) have measured numbers reported above. Live `groq` and `anthropic` API keys are not bundled in the repository, so live model numbers are not fabricated. Known deterministic offline weaknesses remain the 6/27 cross-file synthesis questions (`BEH-05`, `RULE-05`, `MOD-02`, `SUP-03`, `ADV-01`, plus 1 behavior edge case) where lexical anchor extraction stops at 2 files instead of reasoning across 3+ files.

## Failure Analysis & Lessons Learned

1. **CamelCase Query Tokenization & Symbol/Path Boost (`BEH-08`)**: Earlier `hybrid_search_chunks` only split queries with `[a-zA-Z0-9_]{2,}` and treated `SalesOrderForm` as a single term, causing `BEH-08` (`What API endpoint does the SalesOrderForm React component call when submitted?`) to rank backend routes ahead of `frontend/SalesOrderForm.tsx`. Adding CamelCase/snake_case sub-token expansion, an RRF identifier boost (`+0.03`) for matching `file_path` / `symbol_name`, and deterministic tie-breaking raised full Recall@8 from **96.8% (30/31)** to **100.0% (31/31)**.
2. **Block-Context Line Expansion (`RULE-04`, `RULE-07`, `MOD-01`, `MOD-03`)**: Earlier `FakeLLMProvider` selected only isolated single-line keyword matches, missing adjacent `@PreAuthorize` decorators, sibling `Customer` model fields, and multi-line guards. Expanding non-comment structural implementation context (`def `, `class `, `@`, `if `, `raise `) within `+-25` lines of the top matched anchor raised full deterministic faithfulness from **70.4% (19/27)** to **77.8% (21/27)** while keeping prompt-injection immunity at **100.0% (2/2)**.
3. **Stop-Word Dilution on Unanswerable Queries**: Generic words such as `"module"` or `"system"` in `"What cryptocurrency mining algorithm does the payroll module run?"` initially matched module docstrings and prevented `is_not_enough_evidence` from triggering. Filtering generic domain stop-words and requiring a cosine similarity floor (`> 0.05`) brought unanswerable detection to **100% (5/5)**.
4. **Remaining 6/27 Offline Faithfulness Misses (`BEH-05`, `RULE-05`, `MOD-02`, `SUP-03`, `ADV-01`, plus 1 behavior edge case)**: `FakeLLMProvider` extracts up to 2 top-scoring file anchors deterministically; cross-file chains spanning `RULES.md` + `routes.py` + `order_service.py` + `inventory_service.py` require semantic synthesis (`claude-sonnet-4` via `AnthropicLLMProvider`) across all retrieved AST blocks in the prompt.
5. **Java Annotation Parsing Discovery**: Tree-sitter's Java grammar places method annotations inside `method_declaration` modifiers, and Spring path templates like `@PostMapping("/{invoiceId}/sync-erp")` contain `{` characters (so splitting on `{` truncated the path). Using the tree-sitter `body` child byte offset fixed Spring Boot route extraction cleanly.
