"""Unit tests for tree-sitter parsers, 3 framework extractors, and fallback extractor."""

from app.analysis.extractors import parse_and_extract_file


def test_python_fastapi_extractor_on_routes_and_service() -> None:
    code = '''
from fastapi import APIRouter, Depends
from fixtures.erp_sample.backend.models import UserContext

router = APIRouter(prefix="/erp/v1")

@require_roles(Role.FINANCE_MANAGER)
def approve_po(user: UserContext, amount: float) -> None:
    """Approve purchase order."""
    notify_supplier(amount)

@router.post("/purchase-orders/{po_id}/approve")
def approve_po_endpoint(po_id: str, user: UserContext = Depends(get_current_erp_user)):
    return approve_po(user, 100.0)
'''
    parsed = parse_and_extract_file(
        file_path="backend/purchase/routes.py",
        language="python",
        module_name="purchase",
        content=code,
    )
    assert parsed.framework == "fastapi"
    assert parsed.is_fallback_parsed is False
    assert any(
        r.method == "POST" and r.path == "/erp/v1/purchase-orders/{po_id}/approve"
        for r in parsed.routes
    )
    assert any(
        g.guard_name == "require_roles" and "FINANCE_MANAGER" in g.roles_or_permissions
        for g in parsed.permission_guards
    )
    assert any(s.name == "approve_po" and "notify_supplier" in s.calls for s in parsed.symbols)
    assert len(parsed.chunks) >= 2


def test_typescript_react_and_express_extractor() -> None:
    tsx = """
import React from "react";
export function SalesOrderForm({ orderId }: { orderId: string }) {
  async function submit() {
    await fetch(`/erp/v1/sales-orders/${orderId}/submit`, { method: "POST" });
  }
  return <button onClick={submit}>Submit</button>;
}
"""
    parsed_tsx = parse_and_extract_file(
        file_path="frontend/SalesOrderForm.tsx",
        language="tsx",
        module_name="frontend",
        content=tsx,
    )
    assert parsed_tsx.framework == "react-nextjs"
    assert any(
        c.endpoint_path.endswith("/submit") and c.http_method == "POST"
        for c in parsed_tsx.ui_api_calls
    )

    express_ts = """
import express from "express";
const router = express.Router();
router.post("/erp/v1/warehouses/:id/dispatch", requireWarehouseRole, (req, res) => res.json({}));
"""
    parsed_exp = parse_and_extract_file(
        file_path="integrations/warehouseRouter.ts",
        language="typescript",
        module_name="integrations",
        content=express_ts,
    )
    assert parsed_exp.framework == "express"
    assert any(
        r.method == "POST" and "/warehouses/:id/dispatch" in r.path for r in parsed_exp.routes
    )
    assert any("requireWarehouseRole" in g.guard_name for g in parsed_exp.permission_guards)


def test_java_spring_boot_extractor() -> None:
    java_code = """
package com.northstar.billing;
import org.springframework.web.bind.annotation.*;
import org.springframework.security.access.prepost.PreAuthorize;

@RestController
@RequestMapping("/api/billing/invoices")
public class BillingWebhookController {
    @PostMapping("/{invoiceId}/sync-erp")
    @PreAuthorize("hasRole('FINANCE_MANAGER')")
    public String syncInvoiceToLedger(String invoiceId) {
        return "SYNCED";
    }
}
"""
    parsed = parse_and_extract_file(
        file_path="integrations/BillingWebhookController.java",
        language="java",
        module_name="integrations",
        content=java_code,
    )
    assert parsed.framework == "spring-boot"
    assert any(
        r.method == "POST" and r.path == "/api/billing/invoices/{invoiceId}/sync-erp"
        for r in parsed.routes
    ), f"Unexpected routes: {parsed.routes}, symbols: {parsed.symbols}"
    assert any(
        "FINANCE_MANAGER" in g.roles_or_permissions for g in parsed.permission_guards
    ), f"Unexpected guards: {parsed.permission_guards}"


def test_generic_fallback_extractor_marks_lower_confidence() -> None:
    parsed = parse_and_extract_file(
        file_path="scripts/legacy.rb",
        language="ruby",
        module_name="scripts",
        content="def calculate_tax(amount)\n  amount * 0.1\nend\n",
    )
    assert parsed.is_fallback_parsed is True
    assert len(parsed.chunks) == 1
