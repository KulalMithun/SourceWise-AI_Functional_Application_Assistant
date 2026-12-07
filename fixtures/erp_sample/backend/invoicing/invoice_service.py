"""Invoicing and payment cancellation rules for Northstar ERP."""

from decimal import Decimal

from fixtures.erp_sample.backend.auth_guards import require_roles
from fixtures.erp_sample.backend.models import (
    Invoice,
    InvoiceStatus,
    Role,
    SalesOrder,
    UserContext,
)


class InvoiceCancellationDeniedError(Exception):
    """Raised when an invoice cannot be cancelled due to received payments or status."""


class InvoiceService:
    """Handles invoice generation, cancellation checks, and credit notes."""

    def __init__(self) -> None:
        self._invoices: dict[str, Invoice] = {}

    def generate_invoice_for_order(self, order: SalesOrder) -> Invoice:
        """Create an issued invoice matching the shipped sales order total."""
        invoice = Invoice(
            id=f"INV-{order.id}",
            sales_order_id=order.id,
            status=InvoiceStatus.ISSUED,
            total_amount=order.total_amount,
        )
        self._invoices[invoice.id] = invoice
        return invoice

    @require_roles(Role.FINANCE_MANAGER, Role.ADMIN)
    def cancel_invoice(self, user: UserContext, invoice: Invoice) -> Invoice:
        """Cancel an invoice only if status is DRAFT/ISSUED and zero payment was received."""
        if invoice.status not in {InvoiceStatus.DRAFT, InvoiceStatus.ISSUED}:
            raise InvoiceCancellationDeniedError(
                f"Cannot cancel invoice in status {invoice.status}."
            )
        if invoice.payment_received > Decimal("0.00"):
            raise InvoiceCancellationDeniedError(
                "Paid or partially paid invoices cannot be cancelled; issue a credit note instead."
            )
        invoice.status = InvoiceStatus.CANCELLED
        return invoice
