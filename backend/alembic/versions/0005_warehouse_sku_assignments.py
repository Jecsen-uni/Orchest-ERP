"""Track which SKUs should be stocked at each warehouse."""

import sqlalchemy as sa

from alembic import op

revision = "0005_warehouse_sku_assignments"
down_revision = "0004_product_reorder_defaults"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "warehouse_sku_assignments",
        sa.Column("warehouse_id", sa.Uuid(), primary_key=True),
        sa.Column("product_id", sa.Uuid(), primary_key=True),
        sa.ForeignKeyConstraint(["warehouse_id"], ["warehouses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_warehouse_sku_assignments_product_id", "warehouse_sku_assignments", ["product_id"]
    )
    op.execute(
        "INSERT INTO warehouse_sku_assignments (warehouse_id, product_id) "
        "SELECT warehouse_id, product_id FROM inventory_balances"
    )


def downgrade() -> None:
    op.drop_table("warehouse_sku_assignments")
