"""External notification gateway stub for Northstar ERP."""


class NotificationGateway:
    """Dispatches operational emails and webhook alerts."""

    def __init__(self) -> None:
        self.sent_events: list[dict[str, object]] = []

    def send_order_confirmation(self, customer_id: str, order_id: str) -> None:
        self.sent_events.append(
            {"type": "order_confirmation", "customer_id": customer_id, "order_id": order_id}
        )

    def send_low_stock_alert(self, sku: str, remaining_qty: int, is_zero_stock: bool) -> None:
        self.sent_events.append(
            {
                "type": "low_stock_alert",
                "sku": sku,
                "remaining_qty": remaining_qty,
                "is_zero_stock": is_zero_stock,
            }
        )

    def send_po_approved(self, po_id: str, supplier_id: str) -> None:
        self.sent_events.append(
            {"type": "po_approved", "po_id": po_id, "supplier_id": supplier_id}
        )
