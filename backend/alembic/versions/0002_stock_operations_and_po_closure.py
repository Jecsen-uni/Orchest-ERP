"""Record stock operations and support closing PO remainders."""

import sqlalchemy as sa

from alembic import op

revision = "0002_stock_operations"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE po_status ADD VALUE 'CLOSED'")
    op.add_column("purchase_orders", sa.Column("close_reason", sa.Text()))
    op.add_column(
        "purchase_order_items",
        sa.Column("closed_qty", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_check_constraint(
        "ck_po_item_closed_qty",
        "purchase_order_items",
        "closed_qty >= 0 AND received_qty + closed_qty <= ordered_qty",
    )
    op.create_table(
        "stock_operations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("idempotency_key", sa.String(128)),
        sa.Column(
            "actor_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("request", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("kind", "idempotency_key", name="uq_stock_operation_kind_key"),
    )
    for table in ("inventory_movements", "audit_logs"):
        op.add_column(table, sa.Column("operation_id", sa.Uuid()))
        op.create_foreign_key(
            f"fk_{table}_stock_operation",
            table,
            "stock_operations",
            ["operation_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_index(
            f"ix_{table}_operation_id", table, ["operation_id"], unique=table == "audit_logs"
        )


def downgrade() -> None:
    for table in ("inventory_movements", "audit_logs"):
        op.drop_index(f"ix_{table}_operation_id", table)
        op.drop_constraint(f"fk_{table}_stock_operation", table, type_="foreignkey")
        op.drop_column(table, "operation_id")
    op.drop_table("stock_operations")
    op.drop_constraint("ck_po_item_closed_qty", "purchase_order_items", type_="check")
    op.drop_column("purchase_order_items", "closed_qty")
    op.drop_column("purchase_orders", "close_reason")
    # Keep closed orders out of the receiving queue on versions without a CLOSED status.
    op.execute("UPDATE purchase_orders SET status = 'CANCELLED' WHERE status = 'CLOSED'")
    op.execute("ALTER TYPE po_status RENAME TO po_status_with_closed")
    op.execute(
        "CREATE TYPE po_status AS ENUM "
        "('DRAFT', 'SUBMITTED', 'APPROVED', 'PARTIALLY_RECEIVED', 'RECEIVED', 'CANCELLED')"
    )
    op.execute(
        "ALTER TABLE purchase_orders ALTER COLUMN status TYPE po_status "
        "USING status::text::po_status"
    )
    op.execute("DROP TYPE po_status_with_closed")
