"""Persist purchase order PDF jobs and their results."""

import sqlalchemy as sa

from alembic import op

revision = "0006_purchase_order_pdf_jobs"
down_revision = "0005_warehouse_sku_assignments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "purchase_order_pdf_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("purchase_order_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("request_key", sa.String(128), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("run_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("pdf", sa.LargeBinary()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["purchase_order_id"], ["purchase_orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint(
            "purchase_order_id", "requested_by", "request_key", name="uq_po_pdf_job_request"
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_po_pdf_job_attempts_nonnegative"),
    )
    op.create_index(
        "ix_po_pdf_jobs_lookup",
        "purchase_order_pdf_jobs",
        ["purchase_order_id", "requested_by", "created_at"],
    )
    op.create_index("ix_po_pdf_jobs_dispatch", "purchase_order_pdf_jobs", ["status", "run_after"])


def downgrade() -> None:
    op.drop_table("purchase_order_pdf_jobs")
