import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, EmailStr, Field

from app.models.sales_order import SOStatus
from app.schemas.common import ORMBase


class SOItemCreate(BaseModel):
    product_id: uuid.UUID
    qty: int = Field(gt=0, le=2_147_483_647)
    unit_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class SalesOrderCreate(BaseModel):
    warehouse_id: uuid.UUID
    customer_name: str = Field(min_length=2, max_length=180)
    customer_email: EmailStr | None = None
    notes: str | None = Field(default=None, max_length=1000)
    items: list[SOItemCreate] = Field(min_length=1)


class SOItemResponse(ORMBase):
    id: uuid.UUID
    product_id: uuid.UUID
    sku: str
    product_name: str
    qty: int
    unit_price: Decimal | None
    line_total: Decimal | None


class SalesOrderResponse(ORMBase):
    id: uuid.UUID
    so_number: str
    warehouse_id: uuid.UUID
    warehouse_code: str
    warehouse_name: str
    customer_name: str
    customer_email: str | None
    status: SOStatus
    notes: str | None
    total_amount: Decimal | None
    created_by: uuid.UUID
    shipped_at: datetime | None
    created_at: datetime
    updated_at: datetime
    items: list[SOItemResponse]
