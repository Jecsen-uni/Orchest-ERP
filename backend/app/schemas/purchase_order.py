import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.models.purchase_order import POStatus
from app.schemas.common import ORMBase


class POItemCreate(BaseModel):
    product_id: uuid.UUID
    ordered_qty: int = Field(gt=0, le=2_147_483_647)
    unit_cost: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class PurchaseOrderCreate(BaseModel):
    supplier_id: uuid.UUID
    warehouse_id: uuid.UUID
    expected_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)
    items: list[POItemCreate] = Field(min_length=1)


class POReceiveLine(BaseModel):
    product_id: uuid.UUID
    qty_received: int = Field(gt=0, le=2_147_483_647)


class PurchaseOrderReceiveRequest(BaseModel):
    items: list[POReceiveLine] = Field(min_length=1)
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class PurchaseOrderCloseRequest(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class POItemResponse(ORMBase):
    id: uuid.UUID
    product_id: uuid.UUID
    sku: str
    product_name: str
    ordered_qty: int
    received_qty: int
    closed_qty: int
    unit_cost: Decimal | None
    line_total: Decimal | None


class PurchaseOrderResponse(ORMBase):
    id: uuid.UUID
    po_number: str
    supplier_id: uuid.UUID
    supplier_name: str
    warehouse_id: uuid.UUID
    warehouse_code: str
    warehouse_name: str
    status: POStatus
    expected_date: date | None
    notes: str | None
    close_reason: str | None
    total_amount: Decimal | None
    created_by: uuid.UUID
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    items: list[POItemResponse]
