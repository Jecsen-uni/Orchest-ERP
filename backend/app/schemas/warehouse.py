import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMBase


class WarehouseSkuResponse(ORMBase):
    product_id: uuid.UUID
    sku: str
    product_name: str
    is_active: bool


class WarehouseCreate(BaseModel):
    code: str = Field(min_length=2, max_length=32, pattern=r"^[A-Z0-9-]+$")
    name: str = Field(min_length=2, max_length=150)
    location: str = Field(min_length=2, max_length=255)


class WarehouseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    location: str | None = Field(default=None, min_length=2, max_length=255)
    is_active: bool | None = None


class WarehouseResponse(ORMBase):
    id: uuid.UUID
    code: str
    name: str
    location: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
