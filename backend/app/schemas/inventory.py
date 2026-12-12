import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.inventory import MAX_STOCK_QUANTITY, MovementType
from app.schemas.common import ORMBase


class InventoryBalanceResponse(ORMBase):
    id: uuid.UUID
    warehouse_id: uuid.UUID
    warehouse_code: str
    warehouse_name: str
    product_id: uuid.UUID
    sku: str
    product_name: str
    category: str
    unit_cost: Decimal | None
    reorder_point: int
    qty_on_hand: int
    qty_reserved: int
    qty_available: int
    is_low_stock: bool
    updated_at: datetime


class InventoryMovementResponse(ORMBase):
    id: uuid.UUID
    warehouse_id: uuid.UUID
    warehouse_code: str
    product_id: uuid.UUID
    sku: str
    product_name: str
    delta_qty: int
    balance_after: int
    movement_type: MovementType
    reference_type: str
    reference_id: str | None
    operation_id: uuid.UUID | None
    notes: str | None
    created_by: uuid.UUID
    actor_email: str
    created_at: datetime


class InventoryDiscrepancy(BaseModel):
    check: Literal[
        "on_hand", "reserved", "po_receipt", "so_shipment", "operation_audit", "adjustment_audit"
    ]
    warehouse_code: str | None
    sku: str | None
    reference: str | None
    expected: int
    recorded: int


class StockAdjustmentRequest(BaseModel):
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    delta_qty: int = Field(
        ge=-MAX_STOCK_QUANTITY, le=MAX_STOCK_QUANTITY, description="Non-zero integer quantity delta"
    )
    notes: str = Field(min_length=3, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("delta_qty")
    @classmethod
    def check_nonzero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("delta_qty must be non-zero")
        return v


class StockTransferRequest(BaseModel):
    from_warehouse_id: uuid.UUID
    to_warehouse_id: uuid.UUID
    product_id: uuid.UUID
    qty: int = Field(gt=0, le=MAX_STOCK_QUANTITY)
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, max_length=128)
