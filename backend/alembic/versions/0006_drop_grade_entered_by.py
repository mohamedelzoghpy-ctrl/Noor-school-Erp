"""حذف عمود entered_by غير مستخدم من جدول grades

Revision ID: 0006_drop_entered_by
Revises: 0005_grades
Create Date: 2026-12-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006_drop_entered_by"
down_revision: Union[str, None] = "0005_grades"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("grades", "entered_by")


def downgrade() -> None:
    op.add_column("grades", sa.Column("entered_by", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "grades_entered_by_fkey",
        "grades",
        "users",
        ["entered_by"],
        ["id"],
        ondelete="SET NULL",
    )
