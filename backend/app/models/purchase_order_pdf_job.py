import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin


class PdfJobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    RETRYING = "RETRYING"
    READY = "READY"
    FAILED = "FAILED"


class PurchaseOrderPdfJob(TimestampMixin, Base):
    __tablename__ = "purchase_order_pdf_jobs"
    __table_args__ = (
        UniqueConstraint(
            "purchase_order_id", "requested_by", "request_key", name="uq_po_pdf_job_request"
        ),
        CheckConstraint("attempts >= 0", name="ck_po_pdf_job_attempts_nonnegative"),
        Index("ix_po_pdf_jobs_lookup", "purchase_order_id", "requested_by", "created_at"),
        Index("ix_po_pdf_jobs_dispatch", "status", "run_after"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="CASCADE")
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    request_key: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    pdf: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
