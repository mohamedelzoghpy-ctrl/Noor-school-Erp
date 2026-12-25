"""payments table for online portal payments

Revision ID: 0012_payments
Revises: 0011_attachments
Create Date: 2026-12-25
"""

from alembic import op
import sqlalchemy as sa

revision = "0012_payments"
down_revision = "0011_attachments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invoice_id", sa.Integer(), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(length=10), nullable=False, server_default="SAR"),
        sa.Column("provider", sa.String(length=40), nullable=False, server_default="mock"),
        sa.Column("provider_ref", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("checkout_url", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_payments_school_id", "payments", ["school_id"])
    op.create_index("ix_payments_invoice_id", "payments", ["invoice_id"])
    op.create_unique_constraint("uq_payments_provider_ref", "payments", ["provider_ref"])


def downgrade() -> None:
    op.drop_constraint("uq_payments_provider_ref", "payments", type_="unique")
    op.drop_index("ix_payments_invoice_id", table_name="payments")
    op.drop_index("ix_payments_school_id", table_name="payments")
    op.drop_table("payments")
