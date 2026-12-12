import uuid
from decimal import Decimal

from pydantic import BaseModel, Field


class ReorderDefaultWrite(BaseModel):
    supplier_id: uuid.UUID
    quantity: int = Field(gt=0, le=2_147_483_647)
    unit_cost: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class ReorderDefaultResponse(ReorderDefaultWrite):
    product_id: uuid.UUID
    supplier_name: str
    supplier_is_active: bool
    line_total: Decimal
