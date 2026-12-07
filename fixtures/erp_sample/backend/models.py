"""Core domain models for Northstar ERP fixture."""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum


class Role(StrEnum):
    ADMIN = "ADMIN"
    SALES_REP = "SALES_REP"
    WAREHOUSE_CLERK = "WAREHOUSE_CLERK"
    PROCUREMENT_OFFICER = "PROCUREMENT_OFFICER"
    FINANCE_MANAGER = "FINANCE_MANAGER"
    VIEWER = "VIEWER"


class SalesOrderStatus(StrEnum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    SHIPPED = "SHIPPED"
    INVOICED = "INVOICED"
    CANCELLED = "CANCELLED"


class PurchaseOrderStatus(StrEnum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    RECEIVED = "RECEIVED"
    CANCELLED = "CANCELLED"


class InvoiceStatus(StrEnum):
    DRAFT = "DRAFT"
    ISSUED = "ISSUED"
    PAID = "PAID"
    CANCELLED = "CANCELLED"


@dataclass
class UserContext:
    user_id: str
    email: str
    roles: set[Role] = field(default_factory=set)
    permissions: set[str] = field(default_factory=set)


@dataclass
class Customer:
    id: str
    name: str
    credit_limit: Decimal
    outstanding_balance: Decimal
    is_active: bool = True


@dataclass
class InventoryItem:
    sku: str
    name: str
    on_hand_qty: int
    reserved_qty: int
    reorder_point: int
    auto_reorder_enabled: bool = True

    @property
    def available_qty(self) -> int:
        return self.on_hand_qty - self.reserved_qty


@dataclass
class OrderLine:
    sku: str
    qty: int
    unit_price: Decimal
    shipped_qty: int = 0


@dataclass
class SalesOrder:
    id: str
    customer_id: str
    status: SalesOrderStatus
    lines: list[OrderLine]
    override_reason: str | None = None

    @property
    def total_amount(self) -> Decimal:
        return sum((line.qty * line.unit_price for line in self.lines), Decimal("0.00"))


@dataclass
class PurchaseOrder:
    id: str
    supplier_id: str
    status: PurchaseOrderStatus
    lines: list[OrderLine]
    approved_by: str | None = None

    @property
    def total_amount(self) -> Decimal:
        return sum((line.qty * line.unit_price for line in self.lines), Decimal("0.00"))


@dataclass
class Invoice:
    id: str
    sales_order_id: str
    status: InvoiceStatus
    total_amount: Decimal
    payment_received: Decimal = Decimal("0.00")
