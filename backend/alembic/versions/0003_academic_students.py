"""الأكاديمي والطلاب: السنوات، الفصول، الصفوف، الأقسام، المواد، الطلاب والأولياء والتسجيل

Revision ID: 0003_academic_students
Revises: 0002_auth_tokens
Create Date: 2026-12-24
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_academic_students"
down_revision: Union[str, None] = "0002_auth_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _timestamps() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "academic_years",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("school_id", "name", name="uq_academic_years_school_name"),
    )
    op.create_index("ix_academic_years_school_id", "academic_years", ["school_id"])

    op.create_table(
        "terms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("weight", sa.Numeric(5, 2), nullable=False, server_default="100"),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("academic_year_id", "seq", name="uq_terms_year_seq"),
    )
    op.create_index("ix_terms_school_id", "terms", ["school_id"])
    op.create_index("ix_terms_academic_year_id", "terms", ["academic_year_id"])

    op.create_table(
        "grade_levels",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False, server_default="0"),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("school_id", "name", name="uq_grade_levels_school_name"),
    )
    op.create_index("ix_grade_levels_school_id", "grade_levels", ["school_id"])

    op.create_table(
        "subjects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("grade_level_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("code", sa.String(length=30), nullable=True),
        sa.Column("weekly_periods", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_mark", sa.Numeric(6, 2), nullable=False, server_default="100"),
        sa.Column("pass_mark", sa.Numeric(6, 2), nullable=False, server_default="50"),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["grade_level_id"], ["grade_levels.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("school_id", "name", name="uq_subjects_school_name"),
    )
    op.create_index("ix_subjects_school_id", "subjects", ["school_id"])

    op.create_table(
        "sections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("grade_level_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["grade_level_id"], ["grade_levels.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint(
            "academic_year_id", "grade_level_id", "name", name="uq_sections_year_level_name"
        ),
    )
    op.create_index("ix_sections_school_id", "sections", ["school_id"])
    op.create_index("ix_sections_academic_year_id", "sections", ["academic_year_id"])
    op.create_index("ix_sections_grade_level_id", "sections", ["grade_level_id"])

    op.create_table(
        "guardians",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("phone", sa.String(length=30), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("national_id", sa.String(length=30), nullable=True),
        sa.Column("address", sa.String(length=255), nullable=True),
        sa.Column("occupation", sa.String(length=100), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_guardians_school_id", "guardians", ["school_id"])

    op.create_table(
        "students",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("student_no", sa.String(length=30), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("birth_date", sa.Date(), nullable=True),
        sa.Column("gender", sa.String(length=10), nullable=True),
        sa.Column("national_id", sa.String(length=30), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("photo_url", sa.String(length=500), nullable=True),
        sa.Column("admission_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("school_id", "student_no", name="uq_students_school_no"),
    )
    op.create_index("ix_students_school_id", "students", ["school_id"])
    op.create_index("ix_students_school_name", "students", ["school_id", "full_name"])
    op.create_index("ix_students_school_status", "students", ["school_id", "status"])
    op.create_index("ix_students_school_national", "students", ["school_id", "national_id"])

    op.create_table(
        "student_guardians",
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("guardian_id", sa.Integer(), nullable=False),
        sa.Column("relation", sa.String(length=30), nullable=False, server_default="ولي أمر"),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["guardian_id"], ["guardians.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("student_id", "guardian_id"),
    )
    op.create_index("ix_student_guardians_guardian_id", "student_guardians", ["guardian_id"])

    op.create_table(
        "enrollments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("section_id", sa.Integer(), nullable=True),
        sa.Column("roll_no", sa.String(length=20), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("enrolled_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["section_id"], ["sections.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("student_id", "academic_year_id", name="uq_enrollments_student_year"),
    )
    op.create_index("ix_enrollments_school_id", "enrollments", ["school_id"])
    op.create_index("ix_enrollments_academic_year_id", "enrollments", ["academic_year_id"])
    op.create_index("ix_enrollments_section_id", "enrollments", ["section_id"])


def downgrade() -> None:
    op.drop_index("ix_enrollments_section_id", table_name="enrollments")
    op.drop_index("ix_enrollments_academic_year_id", table_name="enrollments")
    op.drop_index("ix_enrollments_school_id", table_name="enrollments")
    op.drop_table("enrollments")

    op.drop_index("ix_student_guardians_guardian_id", table_name="student_guardians")
    op.drop_table("student_guardians")

    op.drop_index("ix_students_school_national", table_name="students")
    op.drop_index("ix_students_school_status", table_name="students")
    op.drop_index("ix_students_school_name", table_name="students")
    op.drop_index("ix_students_school_id", table_name="students")
    op.drop_table("students")

    op.drop_index("ix_guardians_school_id", table_name="guardians")
    op.drop_table("guardians")

    op.drop_index("ix_sections_grade_level_id", table_name="sections")
    op.drop_index("ix_sections_academic_year_id", table_name="sections")
    op.drop_index("ix_sections_school_id", table_name="sections")
    op.drop_table("sections")

    op.drop_index("ix_subjects_school_id", table_name="subjects")
    op.drop_table("subjects")

    op.drop_index("ix_grade_levels_school_id", table_name="grade_levels")
    op.drop_table("grade_levels")

    op.drop_index("ix_terms_academic_year_id", table_name="terms")
    op.drop_index("ix_terms_school_id", table_name="terms")
    op.drop_table("terms")

    op.drop_index("ix_academic_years_school_id", table_name="academic_years")
    op.drop_table("academic_years")
