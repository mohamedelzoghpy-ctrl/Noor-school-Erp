"""الدرجات والتقييمات (فئات واختبارات، درجات طلاب، توزيع التقديرات، نتائج الفصول)

Revision ID: 0005_grades
Revises: 0004_timetable_attendance
Create Date: 2026-12-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_grades"
down_revision: Union[str, None] = "0004_timetable_attendance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_PERMISSIONS = [
    ("grades.view", "grades", "عرض الدرجات والنتائج"),
    ("grades.manage", "grades", "إدارة التقييمات والدرجات"),
]

ROLE_GRANTS = {
    "admin": [code for code, _, _ in NEW_PERMISSIONS],
    "registrar": [code for code, _, _ in NEW_PERMISSIONS],
    "teacher": ["grades.view"],
}


def _timestamps() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _create_tables() -> None:
    op.create_table(
        "assessment_categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("weight", sa.Numeric(5, 2), nullable=False, server_default="100"),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["term_id"], ["terms.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("school_id", "academic_year_id", "term_id", "name", name="uq_cat_year_term_name"),
    )
    op.create_index("ix_categories_school_id", "assessment_categories", ["school_id"])
    op.create_index("ix_categories_term_id", "assessment_categories", ["academic_year_id", "term_id"])
    op.create_index("ix_categories_term_order", "assessment_categories", ["academic_year_id", "term_id", "seq"])

    op.create_table(
        "assessments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=30), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("assessment_type", sa.String(length=20), nullable=False, server_default="exam"),
        sa.Column("max_mark", sa.Numeric(6, 2), nullable=False, server_default="100"),
        sa.Column("pass_mark", sa.Numeric(6, 2), nullable=False, server_default="50"),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("assessment_date", sa.Date(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["term_id"], ["terms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["category_id"], ["assessment_categories.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("school_id", "category_id", "code", name="uq_assessment_category_code"),
    )
    op.create_index("ix_assessments_category_id", "assessments", ["category_id"])
    op.create_index("ix_assessments_school_id", "assessments", ["school_id"])

    op.create_table(
        "grades",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("assessment_id", sa.Integer(), nullable=False),
        sa.Column("score", sa.Numeric(6, 2), nullable=True),
        sa.Column("grade_letter", sa.String(length=2), nullable=True),
        sa.Column("is_pass", sa.Boolean(), nullable=True),
        sa.Column("comments", sa.String(length=255), nullable=True),
        sa.Column("entered_by", sa.Integer(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["term_id"], ["terms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["assessment_id"], ["assessments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["entered_by"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("student_id", "assessment_id", name="uq_grade_student_assessment"),
    )
    op.create_index("ix_grades_student_id", "grades", ["student_id"])
    op.create_index("ix_grades_assessment_id", "grades", ["assessment_id"])

    op.create_table(
        "grade_configs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("min_score", sa.Numeric(6, 2), nullable=False),
        sa.Column("max_score", sa.Numeric(6, 2), nullable=False),
        sa.Column("letter", sa.String(length=10), nullable=False),
        sa.Column("label_ar", sa.String(length=100), nullable=True),
        sa.CheckConstraint("min_score <= max_score", name="ck_grade_configs_range"),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("school_id", "name", name="uq_grade_configs_school_name"),
    )
    op.create_index("ix_grade_configs_school_id", "grade_configs", ["school_id"])

    op.create_table(
        "term_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("weighted_score", sa.Numeric(6, 2), nullable=True),
        sa.Column("letter", sa.String(length=10), nullable=True),
        sa.Column("is_pass", sa.Boolean(), nullable=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("calculations", sa.JSON(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["term_id"], ["terms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("student_id", "subject_id", "term_id", name="uq_term_result_student_subject_term"),
    )
    op.create_index("ix_term_results_student_id", "term_results", ["student_id"])
    op.create_index("ix_term_results_school_term", "term_results", ["school_id", "term_id"])


def _grant_new_permissions() -> None:
    bind = op.get_bind()
    permissions = sa.table(
        "permissions",
        sa.column("id"),
        sa.column("code"),
        sa.column("module"),
        sa.column("name_ar"),
    )
    roles = sa.table("roles", sa.column("id"), sa.column("code"))
    role_permissions = sa.table("role_permissions", sa.column("role_id"), sa.column("permission_id"))

    permission_ids = {}
    for code, module, name_ar in NEW_PERMISSIONS:
        existing = bind.execute(
            sa.select(permissions.c.id).where(permissions.c.code == code)
        ).scalar()
        if existing is None:
            existing = bind.execute(
                permissions.insert()
                .values(code=code, module=module, name_ar=name_ar)
                .returning(permissions.c.id)
            ).scalar()
        permission_ids[code] = existing

    for role in bind.execute(sa.select(roles.c.id, roles.c.code)).all():
        for code in ROLE_GRANTS.get(role.code, []):
            exists = bind.execute(
                sa.select(role_permissions.c.role_id).where(
                    role_permissions.c.role_id == role.id,
                    role_permissions.c.permission_id == permission_ids[code],
                )
            ).scalar()
            if exists is None:
                bind.execute(
                    role_permissions.insert().values(
                        role_id=role.id, permission_id=permission_ids[code]
                    )
                )


def upgrade() -> None:
    _create_tables()
    _grant_new_permissions()


def downgrade() -> None:
    bind = op.get_bind()
    permissions = sa.table("permissions", sa.column("id"), sa.column("code"))
    role_permissions = sa.table("role_permissions", sa.column("permission_id"))
    codes = [code for code, _, _ in NEW_PERMISSIONS]
    permission_ids = [
        row[0]
        for row in bind.execute(sa.select(permissions.c.id).where(permissions.c.code.in_(codes))).all()
    ]
    if permission_ids:
        bind.execute(role_permissions.delete().where(role_permissions.c.permission_id.in_(permission_ids)))
        bind.execute(permissions.delete().where(permissions.c.id.in_(permission_ids)))

    op.drop_table("term_results")
    op.drop_table("grade_configs")
    op.drop_table("grades")
    op.drop_table("assessments")
    op.drop_table("assessment_categories")