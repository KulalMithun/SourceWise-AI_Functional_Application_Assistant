"""Verify the Northstar ERP fixture application business rules behave as documented."""

from decimal import Decimal

import pytest
from fixtures.erp_sample.backend.auth_guards import PermissionDeniedError
from fixtures.erp_sample.backend.inventory.inventory_service import (
    InsufficientStockError,
    InventoryService,
)
from fixtures.erp_sample.backend.invoicing.invoice_service import (
    InvoiceCancellationDeniedError,
    InvoiceService,
)
from fixtures.erp_sample.backend.models import (
    Customer,
    InventoryItem,
    Invoice,
    InvoiceStatus,
    OrderLine,
    PurchaseOrder,
    PurchaseOrderStatus,
    Role,
    SalesOrder,
    SalesOrderStatus,
    UserContext,
)
from fixtures.erp_sample.backend.notifications import NotificationGateway
from fixtures.erp_sample.backend.purchase.po_service import (
    ImmutableOrderError,
    PurchaseOrderService,
)
from fixtures.erp_sample.backend.sales.order_service import (
    CreditLimitExceededError,
    PartialShipmentNotAllowedError,
    SalesOrderService,
)


def test_erp_order_to_cash_and_rules() -> None:
    notifications = NotificationGateway()
    items = {
        "SKU-1": InventoryItem(
            sku="SKU-1", name="Widget", on_hand_qty=10, reserved_qty=0, reorder_point=3
        )
    }
    customers = {
        "CUST-1": Customer(
            id="CUST-1",
            name="Acme",
            credit_limit=Decimal("1000.00"),
            outstanding_balance=Decimal("200.00"),
        )
    }
    inv_svc = InventoryService(items, notifications)
    invoice_svc = InvoiceService()
    so_svc = SalesOrderService(customers, inv_svc, invoice_svc, notifications)

    sales_user = UserContext(user_id="u1", email="sales@northstar.test", roles={Role.SALES_REP})
    wh_user = UserContext(user_id="u2", email="wh@northstar.test", roles={Role.WAREHOUSE_CLERK})
    fin_user = UserContext(user_id="u3", email="fin@northstar.test", roles={Role.FINANCE_MANAGER})

    # Credit limit check
    over_limit_order = SalesOrder(
        id="SO-1",
        customer_id="CUST-1",
        status=SalesOrderStatus.DRAFT,
        lines=[OrderLine(sku="SKU-1", qty=9, unit_price=Decimal("100.00"))],
    )
    with pytest.raises(CreditLimitExceededError):
        so_svc.submit_sales_order(sales_user, over_limit_order)

    # Stock reservation & valid submit
    ok_order = SalesOrder(
        id="SO-2",
        customer_id="CUST-1",
        status=SalesOrderStatus.DRAFT,
        lines=[OrderLine(sku="SKU-1", qty=8, unit_price=Decimal("50.00"))],
    )
    so_svc.submit_sales_order(sales_user, ok_order)
    assert items["SKU-1"].reserved_qty == 8

    # Partial shipment disallowed
    with pytest.raises(PartialShipmentNotAllowedError):
        so_svc.ship_order(wh_user, ok_order, {"SKU-1": 4})

    # Full shipment deducts stock, triggers low-stock alert (remaining=2 <= 3), creates invoice
    invoice = so_svc.ship_order(wh_user, ok_order, {"SKU-1": 8})
    assert ok_order.status == SalesOrderStatus.INVOICED
    assert items["SKU-1"].on_hand_qty == 2
    assert any(ev["type"] == "low_stock_alert" for ev in notifications.sent_events)

    # Unpaid invoice can be cancelled by Finance Manager; paid cannot
    paid_invoice = Invoice(
        id="INV-PAID",
        sales_order_id="SO-2",
        status=InvoiceStatus.ISSUED,
        total_amount=Decimal("400.00"),
        payment_received=Decimal("100.00"),
    )
    with pytest.raises(InvoiceCancellationDeniedError):
        invoice_svc.cancel_invoice(fin_user, paid_invoice)
    invoice_svc.cancel_invoice(fin_user, invoice)
    assert invoice.status == InvoiceStatus.CANCELLED


def test_erp_purchase_order_rules() -> None:
    notifications = NotificationGateway()
    po_svc = PurchaseOrderService(notifications)
    officer = UserContext(user_id="p1", email="po@northstar.test", roles={Role.PROCUREMENT_OFFICER})
    finance = UserContext(user_id="f1", email="fin@northstar.test", roles={Role.FINANCE_MANAGER})

    big_po = PurchaseOrder(
        id="PO-99",
        supplier_id="SUP-1",
        status=PurchaseOrderStatus.PENDING_APPROVAL,
        lines=[OrderLine(sku="SKU-1", qty=100, unit_price=Decimal("60.00"))],
    )
    with pytest.raises(PermissionDeniedError):
        po_svc.approve_purchase_order(officer, big_po)

    po_svc.approve_purchase_order(finance, big_po)
    assert big_po.status == PurchaseOrderStatus.APPROVED

    with pytest.raises(ImmutableOrderError):
        po_svc.update_purchase_order(finance, big_po, [])

    with pytest.raises(InsufficientStockError):
        InventoryService({}, notifications).reserve_stock("MISSING", 1)
