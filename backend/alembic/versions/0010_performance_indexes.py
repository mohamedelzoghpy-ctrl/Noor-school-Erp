"""أداء: فهارس إضافية على أعمدة التصفية/البحث frequente

Revision ID: 0010_performance_indexes
Revises: 0009_staff_transport_inventory_portal
Create Date: 2026-12-25
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0010_performance_indexes"
down_revision: Union[str, None] = "0009_staff_transport_inventory_portal"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


INDEXES = [
    ("students", "ix_students_school_status_created", ["school_id", "status", "created_at"]),
    ("enrollments", "ix_enrollments_school_student", ["school_id", "student_id"]),
    ("invoices", "ix_invoices_school_status", ["school_id", "status"]),
    ("journal_entries", "ix_journal_entries_school_kind", ["school_id", "kind"]),
    ("attendance_records", "ix_attendance_school_date_extra", ["school_id", "attendance_date", "status"]),
    ("grades", "ix_grades_assessment_student", ["assessment_id", "student_id"]),
    ("notifications", "ix_notifications_user_read", ["user_id", "is_read"]),
]


def upgrade() -> None:
    for table, name, cols in INDEXES:
        op.create_index(name, table, cols, if_not_exists=True)


def downgrade() -> None:
    for table, name, cols in INDEXES:
        op.drop_index(name, table_name=table, if_exists=True)