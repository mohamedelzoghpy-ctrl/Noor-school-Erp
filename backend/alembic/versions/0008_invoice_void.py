"""إلغاء الفواتير: أعمدة الحالة والربط بالقيود المحاسبية

Revision ID: 0008_invoice_void
Revises: 0007_fees_accounting
Create Date: 2026-12-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008_invoice_void"
down_revision: Union[str, None] = "0007_fees_accounting"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("invoices", sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("invoices", sa.Column("voided_reason", sa.String(length=255), nullable=True))

    op.add_column("journal_entries", sa.Column("invoice_id", sa.Integer(), nullable=True))
    op.add_column("journal_entries", sa.Column("reversal_of_id", sa.Integer(), nullable=True))

    op.create_foreign_key(
        "journal_entries_invoice_id_fkey",
        "journal_entries",
        "invoices",
        ["invoice_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "journal_entries_reversal_of_id_fkey",
        "journal_entries",
        "journal_entries",
        ["reversal_of_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_journal_entries_invoice_id", "journal_entries", ["invoice_id"])
    op.create_index("ix_journal_entries_reversal_of_id", "journal_entries", ["reversal_of_id"])

    # تعبئة invoice_id للقيود القديمة: ربط قيود الدفع بفواتيرها من نص الملخص
    # داخل نفس المدرسة فقط، مع تخطي الأرقام المكررة داخل المدرسة (الربط ملتبس).
    op.execute(
        """
        UPDATE journal_entries AS je
        SET invoice_id = i.id
        FROM invoices AS i
        WHERE je.invoice_id IS NULL
          AND je.kind = 'payment'
          AND i.school_id = je.school_id
          AND je.memo = 'دفع فاتورة ' || i.number
          AND (
              SELECT COUNT(*) FROM invoices AS dup
              WHERE dup.school_id = i.school_id AND dup.number = i.number
          ) = 1
        """
    )


def downgrade() -> None:
    op.drop_index("ix_journal_entries_reversal_of_id", table_name="journal_entries")
    op.drop_index("ix_journal_entries_invoice_id", table_name="journal_entries")
    op.drop_constraint("journal_entries_reversal_of_id_fkey", "journal_entries", type_="foreignkey")
    op.drop_constraint("journal_entries_invoice_id_fkey", "journal_entries", type_="foreignkey")
    op.drop_column("journal_entries", "reversal_of_id")
    op.drop_column("journal_entries", "invoice_id")
    op.drop_column("invoices", "voided_reason")
    op.drop_column("invoices", "voided_at")
