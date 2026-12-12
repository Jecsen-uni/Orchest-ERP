"""Reject in-place changes to stock movement history."""

from alembic import op

revision = "0003_append_only_stock_ledger"
down_revision = "0002_stock_operations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION reject_inventory_movement_rewrite() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Stock movements are append-only. Post a compensating adjustment.'
                USING ERRCODE = '55000';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER inventory_movements_append_only
        BEFORE UPDATE OR DELETE OR TRUNCATE ON inventory_movements
        FOR EACH STATEMENT EXECUTE FUNCTION reject_inventory_movement_rewrite()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER inventory_movements_append_only ON inventory_movements")
    op.execute("DROP FUNCTION reject_inventory_movement_rewrite()")
