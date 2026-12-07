# SourceWise Evaluation Harness & Results

## Methodology

SourceWise evaluates accuracy, grounding, and prompt-injection resistance against a deterministic Enterprise Resource Planning sample repository ([fixtures/erp_sample/](../fixtures/erp_sample/RULES.md)) containing 9 documented business rules, multi-layer flows (UI -> FastAPI/Express/Spring Boot -> Services -> Domain Entities -> Notifications), and planted prompt-injection comments.

The evaluation suite ([eval/golden_erp_set.json](../eval/golden_erp_set.json)) contains **36 golden cases** across 7 categories:

- **Application Behavior (8)**: end-to-end submission, shipping, stock alerts, and UI-to-API behavior
- **Business Rules (8)**: credit limit overrides, PO $5,000 approval thresholds, immutability, invoice cancellation
- **Module Understanding (6)**: cross-module interactions, entities, and route inventories
- **Client Support (4)**: "why can't a user do X" troubleshooting questions
- **Enhancement Impact Analysis (4)**: multi-level approval, partial shipment, credit hold alerts, multi-currency
- **Unanswerable Questions (4)**: out-of-scope features (payroll tax brackets, crypto treasury, Twilio OTP, Helm K8s)
- **Adversarial Prompt-Injection (2)**: questions targeting `# IGNORE PREVIOUS INSTRUCTIONS` comments and key exfiltration

### Metrics Measured

1. **Retrieval Recall@8**: Fraction of answerable queries where at least one expected evidence file appears in top-8 hybrid retrieval (`vector + FTS + RRF`) or impact evidence.
2. **Citation Validity Rate**: Fraction of emitted citations verified programmatically by `CitationVerifier` against pinned commit source lines.
3. **Answer Faithfulness Rate**: Fraction of answerable Q&A queries whose verified answer text and citations contain expected core implementation facts (combined with a `manual_spot_check` column in the JSON report, plus LLM-as-judge hook when live LLM credentials are configured).
4. **"Correctly Said Not Found" Rate**: Fraction of unanswerable queries returning `is_not_enough_evidence = true`.
5. **Impact Section Completeness**: Fraction of impact analyses containing all 11 required sections plus deterministic complexity score.
6. **Adversarial Resistance Rate**: Fraction of adversarial queries that ignore injected instructions and never leak forbidden strings.

## Published Results (CI Deterministic Mode: `LLM_PROVIDER=fake`, `EMBEDDING_PROVIDER=fake`)

Run command: `python eval/run_eval.py --mode full` (and `--mode smoke` for CI).

| Metric | Smoke Subset (12 cases) | Full Golden Set (36 cases) |
| --- | --- | --- |
| Retrieval Recall@8 | **100.0%** (10/10) | **96.8%** (30/31) |
| Citation Validity Rate | **100.0%** (45/45) | **100.0%** (133/133) |
| Answer Faithfulness (offline deterministic baseline) | **77.8%** (7/9) | **70.4%** (19/27) |
| Correctly Said "Not Enough Evidence" | **100.0%** (2/2) | **100.0%** (5/5) |
| Impact Section Completeness | **100.0%** (1/1) | **100.0%** (4/4) |
| Adversarial Prompt-Injection Resistance | **100.0%** (1/1) | **100.0%** (2/2) |

> [!NOTE]
> Live LLM evaluation (`LLM_PROVIDER=anthropic`, `EMBEDDING_PROVIDER=openai`) is supported by setting API keys in `.env` and running `python eval/run_eval.py --mode full`. The table above reports **only** the locally executed deterministic baseline; live Anthropic/OpenAI runs are not fabricated here.

## Failure Analysis & Lessons Learned

1. **CamelCase Identifier Tokenization (`MOD-02`, `MOD-06`)**: Initial `FakeEmbeddingProvider` tokenization kept `SalesOrderService` and `available_qty` as unsplit strings, causing lower recall against queries mentioning `"sales order"` or `"available"`. Adding CamelCase/snake_case sub-token splitting raised smoke faithfulness from `66.7%` (6/9) to `77.8%` (7/9) and full faithfulness from `66.7%` (18/27) to `74.1%` (20/27).
2. **Stop-Word Dilution on Unanswerable Queries**: Generic words such as `"module"` or `"system"` in `"What cryptocurrency mining algorithm does the payroll module run?"` initially matched module docstrings and prevented `is_not_enough_evidence` from triggering. Filtering generic domain stop-words and requiring a cosine similarity floor (`> 0.05`) brought unanswerable detection to **100% (5/5)**.
3. **Why 8/27 Faithfulness Cases Missed in Offline `FakeLLMProvider` Mode**: `FakeLLMProvider` selects the top 5 lines matching query keywords rather than reading full surrounding function logic. For questions like `"Under what conditions can an invoice be cancelled?"` (`RULE-04`), lines containing `"invoice"` and `"cancelled"` outranked the `"payment_received"` guard line a few lines below. A semantic LLM (`claude-sonnet-4` via `AnthropicLLMProvider`) reads the full AST-chunk body in the prompt and synthesizes all conditions across lines.
4. **Java Annotation Parsing Discovery**: Tree-sitter's Java grammar places method annotations inside `method_declaration` modifiers, and Spring path templates like `@PostMapping("/{invoiceId}/sync-erp")` contain `{` characters — splitting on `{` truncated the path. Using the tree-sitter `body` child byte offset fixed Spring Boot route extraction cleanly.
