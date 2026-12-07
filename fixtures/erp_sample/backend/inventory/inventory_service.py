"""Inventory and warehouse management module for Northstar ERP."""

from fixtures.erp_sample.backend.auth_guards import require_roles
from fixtures.erp_sample.backend.models import InventoryItem, Role, UserContext
from fixtures.erp_sample.backend.notifications import NotificationGateway


class InsufficientStockError(Exception):
    """Raised when available inventory cannot satisfy requested quantity."""


class InventoryService:
    """Manages stock reservations, deductions, and low-stock reorder triggers."""

    def __init__(
        self,
        items: dict[str, InventoryItem],
        notifications: NotificationGateway,
    ) -> None:
        self._items = items
        self._notifications = notifications
        self.draft_requisitions: list[dict[str, object]] = []

    def reserve_stock(self, sku: str, qty: int) -> None:
        """Reserve inventory for a submitted sales order without deducting on-hand stock."""
        if qty <= 0:
            raise ValueError("Reservation quantity must be positive.")
        item = self._items.get(sku)
        if item is None:
            raise InsufficientStockError(f"Unknown SKU: {sku}")
        if item.available_qty < qty:
            raise InsufficientStockError(
                f"Insufficient available stock for {sku}: requested {qty}, available {item.available_qty}."
            )
        item.reserved_qty += qty

    @require_roles(Role.WAREHOUSE_CLERK, Role.ADMIN)
    def deduct_stock(self, user: UserContext, sku: str, qty: int) -> InventoryItem:
        """Deduct reserved and on-hand stock upon shipment; emit alerts at reorder/zero stock."""
        item = self._items[sku]
        if item.on_hand_qty < qty:
            raise InsufficientStockError(f"Cannot deduct {qty} of {sku}; only {item.on_hand_qty} on hand.")
        item.on_hand_qty -= qty
        item.reserved_qty = max(0, item.reserved_qty - qty)

        if item.on_hand_qty == 0 or item.on_hand_qty <= item.reorder_point:
            self._notifications.send_low_stock_alert(
                sku=item.sku,
                remaining_qty=item.on_hand_qty,
                is_zero_stock=(item.on_hand_qty == 0),
            )
            if item.auto_reorder_enabled:
                self.draft_requisitions.append(
                    {
                        "sku": item.sku,
                        "suggested_qty": max(item.reorder_point * 2, 10),
                        "triggered_by": user.email,
                    }
                )
        return item
