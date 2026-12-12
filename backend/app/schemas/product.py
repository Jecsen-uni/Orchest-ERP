import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import ORMBase


class ProductCreate(BaseModel):
    sku: str = Field(min_length=2, max_length=64, pattern=r"^[A-Z0-9-]+$")
    name: str = Field(min_length=2, max_length=200)
    description: str | None = None
    category: str = Field(min_length=2, max_length=100)
    unit_cost: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    reorder_point: int = Field(default=10, ge=0, le=2_147_483_647)
    reorder_qty: int = Field(default=50, ge=0, le=2_147_483_647)


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    category: str | None = Field(default=None, min_length=2, max_length=100)
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    reorder_point: int | None = Field(default=None, ge=0, le=2_147_483_647)
    reorder_qty: int | None = Field(default=None, ge=0, le=2_147_483_647)
    is_active: bool | None = None


class ProductResponse(ORMBase):
    id: uuid.UUID
    sku: str
    name: str
    description: str | None
    category: str
    unit_cost: Decimal | None
    reorder_point: int
    reorder_qty: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
