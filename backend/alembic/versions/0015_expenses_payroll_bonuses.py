"""expenses table and payroll bonuses column

Revision ID: 0015_expenses_payroll_bonuses
Revises: 0014_perf_indexes_wave2
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "0015_expenses_payroll_bonuses"
down_revision = "0014_perf_indexes_wave2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "expenses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "school_id",
            sa.Integer(),
            sa.ForeignKey("schools.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("expense_date", sa.Date(), nullable=False),
        sa.Column("category", sa.String(length=60), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("payment_method", sa.String(length=20), nullable=False, server_default="cash"),
        sa.Column("beneficiary", sa.String(length=150), nullable=True),
        sa.Column("reference", sa.String(length=80), nullable=True),
        sa.Column(
            "journal_entry_id",
            sa.Integer(),
            sa.ForeignKey("journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_expenses_school_date", "expenses", ["school_id", "expense_date"])
    op.create_index("ix_expenses_school_id", "expenses", ["school_id", "id"])

    op.add_column(
        "payroll_items",
        sa.Column("bonuses", sa.Numeric(12, 2), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("payroll_items", "bonuses")
    op.drop_index("ix_expenses_school_id", table_name="expenses")
    op.drop_index("ix_expenses_school_date", table_name="expenses")
    op.drop_table("expenses")
