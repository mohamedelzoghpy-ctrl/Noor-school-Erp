"""Wave 2 performance indexes derived from query plans and hot list endpoints

Revision ID: 0014_perf_indexes_wave2
Revises: 0013_token_version
Create Date: 2026-12-25
"""

import sqlalchemy as sa
from alembic import op

revision = "0014_perf_indexes_wave2"
down_revision = "0013_token_version"
branch_labels = None
depends_on = None

INDEXES = [
    ("invoices", "ix_invoices_school_number", ["school_id", "number"]),
    ("invoices", "ix_invoices_school_year_term", ["school_id", "academic_year_id", "term_id"]),
    ("journal_entries", "ix_journal_entries_school_id", ["school_id", "id"]),
    ("fee_items", "ix_fee_items_school_year", ["school_id", "academic_year_id"]),
    ("grades", "ix_grades_school_term_student", ["school_id", "term_id", "student_id"]),
    ("stock_movements", "ix_stock_movements_school_id", ["school_id", "id"]),
    (
        "student_transport",
        "ix_student_transport_school_year_route",
        ["school_id", "academic_year_id", "route_id"],
    ),
    (
        "enrollments",
        "ix_enrollments_school_year_status_section",
        ["school_id", "academic_year_id", "status", "section_id"],
    ),
]


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    for table, name, cols in INDEXES:
        if table not in tables:
            continue
        existing = {index["name"] for index in inspector.get_indexes(table)}
        if name not in existing:
            op.create_index(name, table, cols)


def downgrade() -> None:
    for table, name, _cols in reversed(INDEXES):
        op.drop_index(name, table_name=table, if_exists=True)
