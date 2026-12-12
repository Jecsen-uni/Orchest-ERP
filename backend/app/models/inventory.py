import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, pg_enum, utc_now

MAX_STOCK_QUANTITY = 2_147_483_647


class MovementType(StrEnum):
    PO_RECEIPT = "PO_RECEIPT"
    SO_SHIPMENT = "SO_SHIPMENT"
    ADJUSTMENT = "ADJUSTMENT"
    TRANSFER_IN = "TRANSFER_IN"
    TRANSFER_OUT = "TRANSFER_OUT"


class InventoryBalance(Base):
    """Current stock snapshot per (warehouse, product), updated atomically under row lock."""

    __tablename__ = "inventory_balances"
    __table_args__ = (
        UniqueConstraint("warehouse_id", "product_id", name="uq_balance_warehouse_product"),
        CheckConstraint("qty_on_hand >= 0", name="ck_balance_qty_on_hand_nonneg"),
        CheckConstraint("qty_reserved >= 0", name="ck_balance_qty_reserved_nonneg"),
        CheckConstraint("qty_reserved <= qty_on_hand", name="ck_balance_reserved_lte_on_hand"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), index=True
    )
    qty_on_hand: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    qty_reserved: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    warehouse = relationship("Warehouse")
    product = relationship("Product")

    @property
    def qty_available(self) -> int:
        return self.qty_on_hand - self.qty_reserved


class InventoryMovement(Base):
    """Stock ledger recording each change in on-hand quantity."""

    __tablename__ = "inventory_movements"
    __table_args__ = (
        CheckConstraint("delta_qty != 0", name="ck_movement_delta_nonzero"),
        CheckConstraint("balance_after >= 0", name="ck_movement_balance_after_nonneg"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), index=True
    )
    delta_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    movement_type: Mapped[MovementType] = mapped_column(
        pg_enum(MovementType, "movement_type"), index=True, nullable=False
    )
    reference_type: Mapped[str] = mapped_column(String(64), nullable=False)
    reference_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    operation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("stock_operations.id", ondelete="RESTRICT"), index=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )

    warehouse = relationship("Warehouse")
    product = relationship("Product")
    actor = relationship("User")
