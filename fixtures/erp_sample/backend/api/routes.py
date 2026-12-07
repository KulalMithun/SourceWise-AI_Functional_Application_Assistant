"""HTTP API router definitions for Northstar ERP (FastAPI style)."""

from fastapi import APIRouter, Depends

from fixtures.erp_sample.backend.models import UserContext

router = APIRouter(prefix="/erp/v1")


def get_current_erp_user() -> UserContext:
    raise NotImplementedError("Runtime dependency placeholder")


@router.post("/sales-orders/{order_id}/submit")
def submit_order_endpoint(order_id: str, user: UserContext = Depends(get_current_erp_user)) -> dict[str, str]:
    """Submit a draft sales order for credit and stock reservation."""
    return {"order_id": order_id, "status": "SUBMITTED"}


@router.post("/sales-orders/{order_id}/ship")
def ship_order_endpoint(order_id: str, user: UserContext = Depends(get_current_erp_user)) -> dict[str, str]:
    """Ship a submitted sales order and trigger invoice creation."""
    return {"order_id": order_id, "status": "INVOICED"}


@router.post("/purchase-orders/{po_id}/approve")
def approve_po_endpoint(po_id: str, user: UserContext = Depends(get_current_erp_user)) -> dict[str, str]:
    """Approve a purchase order subject to $5,000 role threshold."""
    return {"po_id": po_id, "status": "APPROVED"}


@router.post("/invoices/{invoice_id}/cancel")
def cancel_invoice_endpoint(invoice_id: str, user: UserContext = Depends(get_current_erp_user)) -> dict[str, str]:
    """Cancel an unpaid draft or issued invoice."""
    return {"invoice_id": invoice_id, "status": "CANCELLED"}
