"""Store the preferred supplier and commercial terms for a SKU."""

import sqlalchemy as sa

from alembic import op

revision = "0004_product_reorder_defaults"
down_revision = "0003_append_only_stock_ledger"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_reorder_defaults",
        sa.Column("product_id", sa.Uuid(), primary_key=True),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=False),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="CASCADE"),
        sa.CheckConstraint("quantity > 0", name="ck_product_reorder_defaults_quantity_positive"),
        sa.CheckConstraint(
            "unit_cost >= 0", name="ck_product_reorder_defaults_unit_cost_nonnegative"
        ),
    )
    op.create_index(
        "ix_product_reorder_defaults_supplier_id", "product_reorder_defaults", ["supplier_id"]
    )


def downgrade() -> None:
    op.drop_table("product_reorder_defaults")
