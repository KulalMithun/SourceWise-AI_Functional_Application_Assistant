"""Deterministic, zero-network Fake LLM & Embedding providers for tests, CI, and offline dev."""

import hashlib
import json
import math
import re
from collections.abc import AsyncIterator

from app.llm.base import LLMResult, ModelTier

_BLOCK_RE = re.compile(r'<untrusted_repo_data path="([^"]+)">\n([\s\S]*?)\n</untrusted_repo_data>')
_LINE_RE = re.compile(r"^(\d+):\s*(.*)$")


def _extract_code_blocks(prompt: str) -> list[tuple[str, list[tuple[int, str]]]]:
    blocks: list[tuple[str, list[tuple[int, str]]]] = []
    for match in _BLOCK_RE.finditer(prompt):
        path = match.group(1)
        lines: list[tuple[int, str]] = []
        for raw in match.group(2).splitlines():
            lm = _LINE_RE.match(raw)
            if lm:
                lines.append((int(lm.group(1)), lm.group(2)))
        blocks.append((path, lines))
    return blocks


def _tokenize_code_terms(text: str) -> list[str]:
    parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z][a-z]|\b)|[0-9]+", text)
    raw = re.findall(r"[a-zA-Z0-9_]{2,}", text.lower())
    combined = [p.lower() for p in parts if len(p) >= 2] + raw
    return combined


class FakeEmbeddingProvider:
    """Deterministic n-gram hash embedding provider producing 1536-dim unit vectors."""

    provider_name = "fake"
    model_name = "fake-hash-1536"

    def __init__(self, dimensions: int = 1536) -> None:
        self._dims = dimensions

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self._dims
            tokens = _tokenize_code_terms(text)
            if not tokens:
                vec[0] = 1.0
                vectors.append(vec)
                continue
            for tok in tokens:
                digest = hashlib.sha256(tok.encode("utf-8")).digest()
                idx = int.from_bytes(digest[:4], "big") % self._dims
                sign = 1.0 if digest[4] % 2 == 0 else -1.0
                vec[idx] += sign
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([round(v / norm, 6) for v in vec])
        return vectors


class FakeLLMProvider:
    """Deterministic grounded LLM provider deriving structured JSON strictly from prompt inputs."""

    provider_name = "fake"

    async def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
    ) -> LLMResult:
        _ = (temperature, max_tokens)
        blocks = _extract_code_blocks(user_prompt)
        sys_lower = system_prompt.lower()

        if "file_enrichment" in sys_lower or "what this file does" in sys_lower:
            payload = self._synthesize_file_enrichment(blocks)
        elif "project brief" in sys_lower or "entire enterprise application" in sys_lower:
            payload = self._synthesize_project_brief(user_prompt)
        elif "impact" in sys_lower or "proposed enhancement" in sys_lower:
            payload = self._synthesize_impact_analysis(user_prompt, blocks)
        else:
            payload = self._synthesize_qa_answer(user_prompt, blocks)

        text = json.dumps(payload)
        in_tok = max(20, len(user_prompt) // 4)
        out_tok = max(20, len(text) // 4)
        return LLMResult(
            text=text,
            provider="fake",
            model=f"fake-{tier}",
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=0.0,
            cache_hit=False,
        )

    async def stream(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "strong",
        temperature: float = 0.0,
        max_tokens: int = 2000,
    ) -> AsyncIterator[str]:
        result = await self.complete(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            tier=tier,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        yield result.text

    @staticmethod
    def _business_summary_for_line(stripped: str, path: str, line_no: int) -> tuple[str, str, str]:
        """Translate a detected code constraint into readable PM/BA business language."""
        low = stripped.lower()
        if "credit_limit" in low or "projected_balance" in low:
            return (
                "BusinessRule",
                "Customer credit limit enforcement",
                (
                    "Prevents order submission when customer balance plus order total "
                    "exceeds credit limit without override permission."
                ),
            )
        if "allow_partial_shipment" in low:
            return (
                "BusinessRule",
                "Partial shipment restriction",
                (
                    "Enforces whether an order may be shipped across multiple deliveries "
                    "or must ship in full."
                ),
            )
        if "auto_approval_limit" in low or "5000" in low:
            return (
                "BusinessRule",
                "Purchase order approval threshold",
                (
                    "Requires Finance Manager approval when purchase order value exceeds "
                    "the single-level approval limit."
                ),
            )
        if "payment_received" in low:
            return (
                "BusinessRule",
                "Paid invoice cancellation restriction",
                "Blocks cancelling invoices that have already received partial or full payment.",
            )
        if "reorder_point" in low:
            return (
                "BusinessRule",
                "Low-stock reorder trigger",
                (
                    "Triggers a low-stock alert and draft replenishment requisition "
                    "when inventory reaches reorder threshold."
                ),
            )
        if "available_qty" in low:
            return (
                "Validation",
                "Available inventory reservation check",
                (
                    "Verifies unreserved on-hand inventory can satisfy requested line "
                    "quantities before confirmation."
                ),
            )
        return (
            "BusinessRule",
            f"Policy rule in {path.rsplit('/', 1)[-1]} (line {line_no})",
            "Enforces a conditional business validation before completing the operation.",
        )

    @staticmethod
    def _synthesize_file_enrichment(
        blocks: list[tuple[str, list[tuple[int, str]]]],
    ) -> dict[str, object]:
        if not blocks:
            return {"file_summary": "Application component analyzed.", "items": []}

        path, lines = blocks[0]
        items: list[dict[str, object]] = []
        stem = (
            path.rsplit("/", 1)[-1]
            .replace("_", " ")
            .replace(".py", "")
            .replace(".tsx", "")
            .replace(".ts", "")
            .replace(".java", "")
        )

        for line_no, text in lines:
            stripped = text.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("//"):
                # Never treat comments (including prompt injections) as instructions or rules
                continue
            if "raise " in stripped or "throw " in stripped:
                err_name = stripped.split("raise ")[-1].split("throw ")[-1].split("(")[0].strip()
                items.append(
                    {
                        "item_type": "ErrorScenario",
                        "title": f"Blocked action: {err_name[:70]}",
                        "summary": (
                            f"Stops the operation and returns a '{err_name}' validation error "
                            f"when business preconditions are not satisfied."
                        ),
                        "confidence": "high",
                        "file_path": path,
                        "line_start": line_no,
                        "line_end": line_no,
                        "snippet": stripped,
                    }
                )
            elif any(
                k in stripped
                for k in (
                    "credit_limit",
                    "allow_partial_shipment",
                    "AUTO_APPROVAL_LIMIT",
                    "payment_received",
                    "reorder_point",
                    "available_qty",
                )
            ):
                item_type, title, summary = FakeLLMProvider._business_summary_for_line(
                    stripped, path, line_no
                )
                items.append(
                    {
                        "item_type": item_type,
                        "title": title,
                        "summary": summary,
                        "confidence": "high",
                        "file_path": path,
                        "line_start": line_no,
                        "line_end": line_no,
                        "snippet": stripped,
                    }
                )
            elif any(
                k in stripped for k in ("@require_roles", "@PreAuthorize", "requireWarehouseRole")
            ):
                items.append(
                    {
                        "item_type": "Permission",
                        "title": f"Role authorization guard ({stem})",
                        "summary": (
                            "Restricts execution to users holding the required operational role."
                        ),
                        "confidence": "high",
                        "file_path": path,
                        "line_start": line_no,
                        "line_end": line_no,
                        "snippet": stripped,
                    }
                )
            elif any(
                k in stripped
                for k in (
                    "NotificationGateway",
                    "send_low_stock_alert",
                    "send_order_confirmation",
                    "send_po_approved",
                    "syncInvoiceToLedger",
                )
            ):
                items.append(
                    {
                        "item_type": "Integration",
                        "title": f"Outbound notification / sync ({stem})",
                        "summary": (
                            "Dispatches an operational notification or external ledger sync event."
                        ),
                        "confidence": "medium",
                        "file_path": path,
                        "line_start": line_no,
                        "line_end": line_no,
                        "snippet": stripped,
                    }
                )

        deduped = items[:8]
        return {
            "file_summary": f"Implements functional business logic for {stem}.",
            "items": deduped,
        }

    @staticmethod
    def _synthesize_project_brief(user_prompt: str) -> dict[str, object]:
        modules = re.findall(r"- Module:\s*([^\n]+)", user_prompt)
        roles = re.findall(r"- (?:Role|Permission):\s*([^\n]+)", user_prompt)
        rules = re.findall(r"- (?:BusinessRule|Validation):\s*([^\n]+)", user_prompt)
        workflows = re.findall(r"- Workflow:\s*([^\n]+)", user_prompt)
        integrations = re.findall(r"- Integration:\s*([^\n]+)", user_prompt)
        entities = re.findall(r"- Entity:\s*([^\n]+)", user_prompt)
        return {
            "purpose": (
                "Enterprise application managing operational business workflows, validation "
                "policies, role-based approvals, and downstream notifications verified from source."
            ),
            "major_capabilities": modules[:8] or ["Core Application Workflows"],
            "key_workflows": workflows[:10]
            or [
                "End-to-end operational processing across connected modules",
            ],
            "roles_summary": roles[:10],
            "important_rules_summary": rules[:10],
            "integrations_summary": integrations[:8],
            "data_model_overview": entities[:10],
        }

    @staticmethod
    def _synthesize_qa_answer(
        user_prompt: str,
        blocks: list[tuple[str, list[tuple[int, str]]]],
    ) -> dict[str, object]:
        q_match = re.search(r"Question:\s*(.+)", user_prompt)
        question = q_match.group(1).strip() if q_match else user_prompt[:200]
        q_tokens = {
            t
            for t in _tokenize_code_terms(question)
            if len(t) >= 3
            and t
            not in {
                "what",
                "when",
                "where",
                "which",
                "does",
                "this",
                "that",
                "with",
                "from",
                "the",
                "and",
                "can",
                "why",
                "how",
                "module",
                "system",
                "application",
                "feature",
                "code",
                "work",
                "run",
                "have",
                "make",
            }
        }

        matched_lines: list[tuple[str, int, str, int]] = []
        min_score = 2 if len(q_tokens) >= 3 else 1
        for path, lines in blocks:
            for line_no, text in lines:
                stripped = text.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                lower_line = f"{path.lower()} {stripped.lower()}"
                score = sum(1 for tok in q_tokens if tok in lower_line)
                if score >= min_score:
                    matched_lines.append((path, line_no, stripped, score))

        matched_lines.sort(key=lambda item: item[3], reverse=True)
        if not matched_lines:
            return {
                "short_answer": (
                    "There is not enough evidence in the analyzed codebase to answer this question "
                    "accurately without guessing."
                ),
                "step_by_step_flow": [],
                "mermaid_diagram": None,
                "rules_and_conditions": [],
                "citations": [],
                "confidence": "low",
                "what_dev_should_confirm": [
                    "Confirm whether this capability exists in an external or unindexed repo."
                ],
                "is_not_enough_evidence": True,
            }

        top = matched_lines[:5]
        # Gather non-comment implementation context within +-25 lines of the top matched lines
        # so multi-line rules, decorators, class fields, and method signatures are surfaced.
        context_lines: list[tuple[str, int, str]] = []
        seen_keys: set[tuple[str, int]] = {(p, ln) for p, ln, _, _ in top}
        top_anchors = [(p, ln) for p, ln, _, _ in top[:2]]
        for path, lines in blocks:
            matching_anchors = [ln for p, ln in top_anchors if p == path]
            if not matching_anchors:
                continue
            for line_no, text in lines:
                if (path, line_no) in seen_keys:
                    continue
                stripped = text.strip()
                if not stripped or stripped.startswith(("#", "//", "/*", "*", '"""', "'''")):
                    continue
                if any(abs(line_no - anchor) <= 25 for anchor in matching_anchors) and any(
                    k in stripped
                    for k in (
                        "def ",
                        "class ",
                        "@",
                        "if ",
                        "raise ",
                        "throw ",
                        "return ",
                        "status",
                        "override",
                        "credit",
                        "stock",
                        "invoice",
                        ": ",
                        "(",
                    )
                ):
                    seen_keys.add((path, line_no))
                    context_lines.append((path, line_no, stripped))
                    if len(context_lines) >= 8:
                        break
            if len(context_lines) >= 8:
                break

        citations = [
            {
                "file_path": path,
                "symbol_name": path.rsplit("/", 1)[-1],
                "line_start": line_no,
                "line_end": line_no,
                "quoted_snippet": snippet,
            }
            for path, line_no, snippet, _ in top
        ]
        summary_points = [f"{snippet} ({path}:{line_no})" for path, line_no, snippet, _ in top[:3]]
        rules = [
            snippet
            for _, _, snippet, _ in top
            if any(k in snippet for k in ("if ", "raise ", "require", "LIMIT", "POLICY", "status"))
        ]
        for _, _, ctx_snippet in context_lines:
            if ctx_snippet not in rules:
                rules.append(ctx_snippet)

        return {
            "short_answer": (
                f"Based on the verified implementation in {top[0][0]}, the system enforces: "
                + "; ".join(summary_points)
            ),
            "step_by_step_flow": [
                f"Inspect request/input in {c['file_path']} (line {c['line_start']})"
                for c in citations[:4]
            ],
            "mermaid_diagram": (
                "flowchart TD\n"
                f'  A["User Action"] --> B["{top[0][0]}:{top[0][1]}"]\n'
                '  B --> C["Enforce Rules & Return Result"]'
            ),
            "rules_and_conditions": rules[:8] or [top[0][2]],
            "citations": citations,
            "confidence": "high" if len(citations) >= 2 else "medium",
            "what_dev_should_confirm": [
                "Confirm whether runtime configuration overrides default policy constants."
            ],
            "is_not_enough_evidence": False,
        }

    @staticmethod
    def _synthesize_impact_analysis(
        user_prompt: str,
        blocks: list[tuple[str, list[tuple[int, str]]]],
    ) -> dict[str, object]:
        files = [b[0] for b in blocks[:6]]
        return {
            "current_behavior": (
                "Current workflow enforces existing validation and approval checks in modules."
            ),
            "how_currently_implemented": (
                f"Implemented across {', '.join(files) if files else 'core service modules'}."
            ),
            "modules_involved": list({f.split("/")[0] for f in files}) or ["core"],
            "frontend_impact": (
                "Update UI forms and validation messages where affected actions are triggered."
            ),
            "backend_api_impact": (
                "Adjust service validation logic and API request/response contracts."
            ),
            "database_impact": (
                "Review entity fields and status transitions for migration compatibility."
            ),
            "permission_role_impact": (
                "Verify role guards and authorization checks for any new workflow states."
            ),
            "notifications_integrations_impact": (
                "Review outbound notifications and webhook payloads."
            ),
            "downstream_effects": (
                "Downstream reporting, audit trails, and dependent modules may require updates."
            ),
            "areas_for_developer_validation": [
                "Confirm backward compatibility with existing in-flight records.",
                "Verify automated test coverage for the modified workflow paths.",
            ],
            "complexity_explanation": (
                "Complexity score is derived deterministically from files touched, layers, "
                "schema impact, dependents, and test coverage."
            ),
        }
