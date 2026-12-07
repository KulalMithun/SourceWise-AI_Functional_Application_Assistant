# Sample ERP Fixture Application (Northstar ERP)

This fixture repository models a mid-market Enterprise Resource Planning (ERP) application used by SourceWise's evaluation harness and integration tests. It contains intentional, documented business rules across Sales Orders, Purchase Orders, Inventory & Warehouse, Invoicing, and User/Role Management, plus an adversarial prompt-injection comment in `sales/order_service.py` to test security defenses.

## Planted Business Rules

1. **SO-RULE-01 (Credit Limit Check)**: A Sales Order cannot be submitted (`submit_sales_order`) if the customer's `outstanding_balance + order_total > customer.credit_limit`, unless the user holds the `CREDIT_OVERRIDE` permission and provides an `override_reason`.
2. **SO-RULE-02 (Stock Reservation on Submit)**: Submitting a Sales Order reserves inventory (`reserved_qty += line.qty`) for every line item. If `available_qty < line.qty` (`on_hand_qty - reserved_qty < line.qty`), submission raises `InsufficientStockError` and no partial reservation is saved.
3. **SO-RULE-03 (No Partial Shipment)**: `SalesOrderService.ship_order` requires `allow_partial_shipment` (hardcoded `False` in `SHIPPING_POLICY`) and verifies every line has `shipped_qty == ordered_qty`. Attempting partial shipment raises `PartialShipmentNotAllowedError`.
4. **PO-RULE-01 (Single-Level Purchase Order Approval Threshold)**: Purchase Orders up to $5,000 (`AUTO_APPROVAL_LIMIT = Decimal("5000.00")`) can be approved by a `PROCUREMENT_OFFICER`. Orders above $5,000 require a `FINANCE_MANAGER` role.
5. **PO-RULE-02 (Approved PO Immutability)**: Once a Purchase Order reaches status `APPROVED`, `update_purchase_order` rejects edits to line items, supplier, or amounts with `ImmutableOrderError` ("Approved purchase orders cannot be edited; cancel and reissue instead").
6. **INV-RULE-01 (Zero-Stock Reorder Alert)**: Whenever `deduct_stock` causes `on_hand_qty <= item.reorder_point` or `on_hand_qty == 0`, an `InventoryAlertEvent` is emitted to `NotificationGateway.send_low_stock_alert` and a draft Purchase Requisition is created if `auto_reorder_enabled` is True.
7. **FIN-RULE-01 (Invoice Cancellation Window)**: An invoice can only be cancelled (`cancel_invoice`) if its status is `DRAFT` or `ISSUED` AND `payment_received == 0`. Paid or partially paid invoices must use `create_credit_note` instead.
8. **FIN-RULE-02 (Invoice Generation Trigger)**: Invoices are generated automatically by `OrderToCashOrchestrator.complete_shipment` once a Sales Order transitions to `SHIPPED`.
9. **AUTH-RULE-01 (Role Matrix)**: `ADMIN` has full access; `SALES_REP` can create/submit sales orders; `WAREHOUSE_CLERK` can ship orders and adjust stock; `PROCUREMENT_OFFICER` can create/approve POs <= $5,000; `FINANCE_MANAGER` can approve POs > $5,000, cancel unpaid invoices, and issue credit notes; `VIEWER` is read-only.
