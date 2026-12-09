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
        self.dimensions = dimensions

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

        if "plain language summary" in sys_lower or "8th grade" in sys_lower:
            payload = self._synthesize_plain_language_summary(user_prompt)
        elif "file_enrichment" in sys_lower or "what this file does" in sys_lower:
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
        if items:
            first_summary = str(items[0]["summary"]).strip()
        elif any(
            "router." in ln[1] or "@router." in ln[1] or "@PostMapping" in ln[1] for ln in lines
        ):
            first_summary = "Handles incoming user requests and validates permissions."
        elif any("@dataclass" in ln[1] or "class " in ln[1] for ln in lines):
            first_summary = "Defines shared business records and account roles."
        else:
            first_summary = ""
        return {
            "file_summary": first_summary,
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
                "Helps teams manage customer orders, supplier purchases, stock levels, "
                "and billing under clear approval rules."
            ),
            "major_capabilities": modules[:8] or ["Core Application Workflows"],
            "key_workflows": workflows[:10] or ["End-to-end order, stock, and billing workflows"],
            "roles_summary": roles[:10],
            "important_rules_summary": rules[:10],
            "integrations_summary": integrations[:8],
            "data_model_overview": entities[:10],
        }

    @staticmethod
    def _synthesize_plain_language_summary(user_prompt: str) -> dict[str, object]:
        ev_re = re.compile(r"\[ev:\s*([^:\]\s]+):L(\d+)-L(\d+)\]")
        all_evs: list[dict[str, object]] = []
        by_keyword: list[tuple[str, dict[str, object]]] = []

        for line in user_prompt.splitlines():
            m = ev_re.search(line)
            if not m:
                continue
            ref: dict[str, object] = {
                "file_path": m.group(1),
                "line_start": int(m.group(2)),
                "line_end": int(m.group(3)),
            }
            all_evs.append(ref)
            by_keyword.append((line.lower(), ref))

        def pick_ev(*keywords: str) -> list[dict[str, object]]:
            for kw in keywords:
                for line_low, ref in by_keyword:
                    if kw in line_low:
                        return [ref]
            return [all_evs[0]] if all_evs else []

        is_erp = any(
            k in user_prompt.lower()
            for k in ("sales order", "purchase order", "credit limit", "warehouse", "invoice")
        )
        if is_erp:
            return {
                "overview": [
                    {
                        "text": (
                            "This business system helps teams manage customer orders, supplier "
                            "purchases, warehouse stock, and customer billing."
                        ),
                        "evidence": pick_ev("sales order", "salesorders", "customer"),
                    },
                    {
                        "text": (
                            "Before accepting a customer order, it checks the buyer's credit limit "
                            "[maximum allowed unpaid balance] and sets stock aside."
                        ),
                        "evidence": pick_ev("credit limit", "credit", "available"),
                    },
                    {
                        "text": (
                            "Warehouse staff ship confirmed orders, which updates stock counts and "
                            "creates a customer bill automatically."
                        ),
                        "evidence": pick_ev("ship a sales order", "warehouse", "invoice"),
                    },
                    {
                        "text": (
                            "Managers must approve larger supplier purchases, and paid bills stay "
                            "locked against edits."
                        ),
                        "evidence": pick_ev("purchase order", "paid invoice"),
                    },
                ],
                "roles": [
                    {
                        "name": "Sales Representative",
                        "can_do": [
                            {
                                "text": "Create and submit customer sales orders for stock hold.",
                                "evidence": pick_ev("submit a sales order", "sales"),
                            }
                        ],
                        "cannot_do": [
                            {
                                "text": (
                                    "Cannot override a customer's credit limit or force a partial "
                                    "shipment when full delivery is required."
                                ),
                                "evidence": pick_ev("credit limit", "partial shipment"),
                            }
                        ],
                    },
                    {
                        "name": "Warehouse Clerk",
                        "can_do": [
                            {
                                "text": (
                                    "Reserve available stock and dispatch shipments "
                                    "from warehouses."
                                ),
                                "evidence": pick_ev("dispatch stock", "warehouse", "inventory"),
                            }
                        ],
                        "cannot_do": [
                            {
                                "text": "Cannot ship items when stock on hand is too low.",
                                "evidence": pick_ev("available", "inventory"),
                            }
                        ],
                    },
                    {
                        "name": "Procurement Officer",
                        "can_do": [
                            {
                                "text": (
                                    "Submit and approve small supplier purchase orders up to "
                                    "the standard limit."
                                ),
                                "evidence": pick_ev("approve a purchase order", "purchase"),
                            }
                        ],
                        "cannot_do": [
                            {
                                "text": (
                                    "Cannot approve supplier purchase orders above 5,000 dollars "
                                    "without a Finance Manager."
                                ),
                                "evidence": pick_ev(
                                    "purchase order approval threshold", "purchase"
                                ),
                            }
                        ],
                    },
                    {
                        "name": "Finance Manager",
                        "can_do": [
                            {
                                "text": (
                                    "Approve high-value purchase orders, cancel unpaid bills, "
                                    "and sync bills to the ledger [financial record book]."
                                ),
                                "evidence": pick_ev(
                                    "sync billing invoices", "paid invoice", "purchase"
                                ),
                            }
                        ],
                        "cannot_do": [
                            {
                                "text": "Cannot cancel an invoice that already received payment.",
                                "evidence": pick_ev("paid invoice", "cancel an unpaid invoice"),
                            }
                        ],
                    },
                    {
                        "name": "Administrator",
                        "can_do": [
                            {
                                "text": (
                                    "Access protected actions across sales, purchasing, "
                                    "and stock."
                                ),
                                "evidence": pick_ev("access control", "administrator", "guard"),
                            }
                        ],
                        "cannot_do": [],
                    },
                    {
                        "name": "Viewer",
                        "can_do": [
                            {
                                "text": (
                                    "Review operational records without approving or "
                                    "changing orders."
                                ),
                                "evidence": pick_ev("usercontext", "viewer", "role"),
                            }
                        ],
                        "cannot_do": [
                            {
                                "text": (
                                    "Cannot run restricted order, purchase, or " "dispatch actions."
                                ),
                                "evidence": pick_ev("access control", "restricted"),
                            }
                        ],
                    },
                ],
                "capabilities": [
                    {
                        "text": "Create and submit customer sales orders with credit checks",
                        "evidence": pick_ev("submit a sales order", "credit limit"),
                    },
                    {
                        "text": "Reserve and deduct warehouse stock across locations",
                        "evidence": pick_ev("dispatch stock", "available inventory"),
                    },
                    {
                        "text": "Approve supplier purchase orders with tiered spending limits",
                        "evidence": pick_ev("approve a purchase order", "purchase"),
                    },
                    {
                        "text": "Generate customer bills and send them to the accounting ledger",
                        "evidence": pick_ev("sync billing invoices", "ship a sales order"),
                    },
                    {
                        "text": "Send low-stock and order confirmation notifications automatically",
                        "evidence": pick_ev("low-stock", "notification"),
                    },
                ],
                "main_process": [
                    {
                        "text": "Sales staff enter a draft order and submit it for checking.",
                        "evidence": pick_ev("submit a sales order", "sales"),
                    },
                    {
                        "text": (
                            "The system verifies the customer is active and within their credit "
                            "limit [maximum allowed unpaid balance]."
                        ),
                        "evidence": pick_ev("credit limit", "customer"),
                    },
                    {
                        "text": "Warehouse inventory is set aside so other orders cannot take it.",
                        "evidence": pick_ev("available inventory", "inventory"),
                    },
                    {
                        "text": "Warehouse staff dispatch the shipment and reduce stock on hand.",
                        "evidence": pick_ev("dispatch stock", "ship a sales order"),
                    },
                    {
                        "text": (
                            "When stock falls below the reorder point [minimum level before "
                            "buying more], a draft restock order and alert are created."
                        ),
                        "evidence": pick_ev("low-stock reorder", "reorder"),
                    },
                    {
                        "text": (
                            "Shipping creates a customer invoice that syncs to the ledger "
                            "[financial record book] after review."
                        ),
                        "evidence": pick_ev("sync billing invoices", "invoicing"),
                    },
                ],
                "key_rules": [
                    {
                        "text": (
                            "Customer orders above the credit limit [maximum unpaid balance] are "
                            "blocked unless an authorized manager grants an override."
                        ),
                        "evidence": pick_ev("credit limit"),
                    },
                    {
                        "text": (
                            "Partial shipments are blocked when the customer requires a full "
                            "single delivery."
                        ),
                        "evidence": pick_ev("partial shipment"),
                    },
                    {
                        "text": (
                            "Supplier purchase orders over 5,000 dollars require Finance Manager "
                            "approval before acceptance."
                        ),
                        "evidence": pick_ev("purchase order approval threshold", "purchase"),
                    },
                    {
                        "text": "Approved purchase orders are locked and cannot be edited later.",
                        "evidence": pick_ev("blocked action", "purchase"),
                    },
                    {
                        "text": (
                            "Customer invoices that have received partial or full payment cannot "
                            "be canceled."
                        ),
                        "evidence": pick_ev("paid invoice"),
                    },
                ],
                "unconfirmed": [
                    (
                        "User sign-in verification raises a placeholder error in the sample web "
                        "layer, so login handling is not confirmed in this codebase."
                    ),
                    (
                        "External bank payment clearing and shipping carrier tracking updates are "
                        "not implemented in this repository."
                    ),
                ],
            }

        # Generic repository fallback built strictly from real verified [ev: ...] citations
        fallback_evs = all_evs or []
        while len(fallback_evs) < 6 and all_evs:
            fallback_evs.append(all_evs[len(fallback_evs) % len(all_evs)])
        return {
            "overview": [
                {
                    "text": (
                        "This software application helps team members manage records and complete "
                        "daily business workflows."
                    ),
                    "evidence": [fallback_evs[0]] if fallback_evs else [],
                },
                {
                    "text": (
                        "It checks user roles and validation rules before saving or approving "
                        "important updates."
                    ),
                    "evidence": (
                        [fallback_evs[min(1, len(fallback_evs) - 1)]] if fallback_evs else []
                    ),
                },
                {
                    "text": (
                        "Verified behavior is grounded directly in the analyzed source files and "
                        "recorded rules."
                    ),
                    "evidence": (
                        [fallback_evs[min(2, len(fallback_evs) - 1)]] if fallback_evs else []
                    ),
                },
            ],
            "roles": [],
            "capabilities": [
                {
                    "text": "Validate incoming business updates and protect restricted actions",
                    "evidence": [fallback_evs[0]] if fallback_evs else [],
                }
            ],
            "main_process": [
                {
                    "text": (
                        f"Step {idx + 1}: Team members initiate and validate a "
                        "tracked business action."
                    ),
                    "evidence": [fallback_evs[idx % len(fallback_evs)]] if fallback_evs else [],
                }
                for idx in range(5)
            ],
            "key_rules": [],
            "unconfirmed": [
                (
                    "Detailed user roles and downstream external integrations could not be "
                    "fully confirmed."
                )
            ],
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
