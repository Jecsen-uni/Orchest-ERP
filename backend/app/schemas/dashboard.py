import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel

from app.models.purchase_order import PurchaseOrderQueue


class LowStockItem(BaseModel):
    warehouse_id: uuid.UUID
    warehouse_code: str
    product_id: uuid.UUID
    sku: str
    product_name: str
    qty_on_hand: int
    qty_reserved: int
    qty_available: int
    qty_incoming: int
    reorder_point: int
    reorder_qty: int


class MovementTrendPoint(BaseModel):
    date: str
    inbound_qty: int
    outbound_qty: int


class PurchaseOrderQueueItem(BaseModel):
    id: uuid.UUID
    po_number: str
    supplier_name: str
    warehouse_code: str
    expected_date: date | None
    qty_remaining: int


class PurchaseOrderQueueSummary(BaseModel):
    total: int
    items: list[PurchaseOrderQueueItem]


class DashboardSummaryResponse(BaseModel):
    total_skus: int
    active_warehouses: int
    total_inventory_value: Decimal | None
    low_stock_count: int
    low_stock_page: int
    low_stock_pages: int
    open_purchase_orders: int
    purchase_order_queues: dict[PurchaseOrderQueue, PurchaseOrderQueueSummary]
    pending_sales_orders: int
    low_stock_items: list[LowStockItem]
    movement_trend: list[MovementTrendPoint]
