import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.schemas.common import ORMBase


class SupplierCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    contact_name: str = Field(min_length=2, max_length=120)
    contact_email: EmailStr
    phone: str | None = Field(default=None, max_length=50)
    lead_time_days: int = Field(default=7, ge=0, le=365)
    payment_terms: str = Field(default="NET 30", min_length=2, max_length=64)


class SupplierUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    contact_name: str | None = Field(default=None, min_length=2, max_length=120)
    contact_email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    lead_time_days: int | None = Field(default=None, ge=0, le=365)
    payment_terms: str | None = Field(default=None, min_length=2, max_length=64)
    is_active: bool | None = None


class SupplierResponse(ORMBase):
    id: uuid.UUID
    name: str
    contact_name: str
    contact_email: EmailStr
    phone: str | None
    lead_time_days: int
    payment_terms: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
