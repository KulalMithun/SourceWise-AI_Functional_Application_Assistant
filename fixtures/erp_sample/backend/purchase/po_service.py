"""Purchase Order management and approval workflow for Northstar ERP."""

from decimal import Decimal

from fixtures.erp_sample.backend.auth_guards import PermissionDeniedError, require_roles
from fixtures.erp_sample.backend.models import (
    OrderLine,
    PurchaseOrder,
    PurchaseOrderStatus,
    Role,
    UserContext,
)
from fixtures.erp_sample.backend.notifications import NotificationGateway

AUTO_APPROVAL_LIMIT = Decimal("5000.00")


class ImmutableOrderError(Exception):
    """Raised when attempting to modify an already-approved purchase order."""


class PurchaseOrderService:
    """Manages purchase order drafting, updates, and single-level approval rules."""

    def __init__(self, notifications: NotificationGateway) -> None:
        self._notifications = notifications
        self._orders: dict[str, PurchaseOrder] = {}

    @require_roles(Role.PROCUREMENT_OFFICER, Role.FINANCE_MANAGER, Role.ADMIN)
    def update_purchase_order(
        self,
        user: UserContext,
        po: PurchaseOrder,
        new_lines: list[OrderLine],
    ) -> PurchaseOrder:
        """Edit purchase order lines only while in DRAFT or PENDING_APPROVAL status."""
        if po.status == PurchaseOrderStatus.APPROVED:
            raise ImmutableOrderError(
                "Approved purchase orders cannot be edited; cancel and reissue instead."
            )
        if po.status in {PurchaseOrderStatus.RECEIVED, PurchaseOrderStatus.CANCELLED}:
            raise ImmutableOrderError(f"Purchase order in status {po.status} cannot be edited.")
        po.lines = new_lines
        return po

    @require_roles(Role.PROCUREMENT_OFFICER, Role.FINANCE_MANAGER, Role.ADMIN)
    def approve_purchase_order(self, user: UserContext, po: PurchaseOrder) -> PurchaseOrder:
        """Approve a purchase order using single-level threshold rules ($5,000 limit)."""
        if po.status not in {PurchaseOrderStatus.DRAFT, PurchaseOrderStatus.PENDING_APPROVAL}:
            raise ValueError(f"Cannot approve purchase order in status {po.status}.")

        if po.total_amount > AUTO_APPROVAL_LIMIT:
            if Role.FINANCE_MANAGER not in user.roles and Role.ADMIN not in user.roles:
                raise PermissionDeniedError(
                    f"Purchase orders exceeding {AUTO_APPROVAL_LIMIT} require FINANCE_MANAGER approval."
                )

        po.status = PurchaseOrderStatus.APPROVED
        po.approved_by = user.user_id
        self._orders[po.id] = po
        self._notifications.send_po_approved(po.id, po.supplier_id)
        return po
