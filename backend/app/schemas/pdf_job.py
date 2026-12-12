import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.purchase_order_pdf_job import PdfJobStatus
from app.schemas.common import ORMBase


class CreatePdfJob(BaseModel):
    request_key: str = Field(min_length=16, max_length=128)


class PdfJobResponse(ORMBase):
    id: uuid.UUID
    purchase_order_id: uuid.UUID
    request_key: str
    status: PdfJobStatus
    attempts: int
    created_at: datetime
    updated_at: datetime
