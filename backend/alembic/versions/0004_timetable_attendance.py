"""المعلمون والحصص والجدول الأسبوعي والحضور (جدول حضور مقسّم في PostgreSQL)

Revision ID: 0004_timetable_attendance
Revises: 0003_academic_students
Create Date: 2026-12-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_timetable_attendance"
down_revision: Union[str, None] = "0003_academic_students"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_PERMISSIONS = [
    ("timetable.view", "timetable", "عرض الجدول الدراسي"),
    ("timetable.manage", "timetable", "إدارة الجدول الدراسي"),
    ("attendance.view", "attendance", "عرض الحضور"),
    ("attendance.manage", "attendance", "تسجيل الحضور"),
]

ROLE_GRANTS = {
    "admin": [code for code, _, _ in NEW_PERMISSIONS],
    "registrar": [code for code, _, _ in NEW_PERMISSIONS],
    "teacher": ["timetable.view", "attendance.view", "attendance.manage"],
}


def _timestamps() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _create_attendance_table() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # جدول مقسّم حسب السنة الميلادية: 54 مليون سجل سنويًا لـ 50 ألف طالب.
        op.execute(
            """
            CREATE TABLE attendance_records (
                id BIGSERIAL NOT NULL,
                school_id INTEGER NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
                academic_year_id INTEGER NOT NULL REFERENCES academic_years(id) ON DELETE CASCADE,
                section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
                student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
                attendance_date DATE NOT NULL,
                period_no SMALLINT NOT NULL DEFAULT 0,
                status VARCHAR(10) NOT NULL,
                reason VARCHAR(200),
                recorded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                PRIMARY KEY (id, attendance_date),
                CONSTRAINT uq_attendance_student_slot UNIQUE (student_id, attendance_date, period_no),
                CONSTRAINT ck_attendance_status CHECK (status IN ('present', 'absent', 'late', 'excused'))
            ) PARTITION BY RANGE (attendance_date)
            """
        )
        for year in range(2024, 2034):
            op.execute(
                f"CREATE TABLE attendance_records_{year} PARTITION OF attendance_records "
                f"FOR VALUES FROM ('{year}-01-01') TO ('{year + 1}-01-01')"
            )
        op.execute("CREATE INDEX ix_attendance_school_date ON attendance_records (school_id, attendance_date)")
        op.execute(
            "CREATE INDEX ix_attendance_section_date "
            "ON attendance_records (school_id, section_id, attendance_date, period_no)"
        )
        op.execute("CREATE INDEX ix_attendance_student_date ON attendance_records (student_id, attendance_date)")
    else:
        op.create_table(
            "attendance_records",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("school_id", sa.Integer(), nullable=False),
            sa.Column("academic_year_id", sa.Integer(), nullable=False),
            sa.Column("section_id", sa.Integer(), nullable=False),
            sa.Column("student_id", sa.Integer(), nullable=False),
            sa.Column("attendance_date", sa.Date(), nullable=False),
            sa.Column("period_no", sa.SmallInteger(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(length=10), nullable=False),
            sa.Column("reason", sa.String(length=200), nullable=True),
            sa.Column("recorded_by", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["section_id"], ["sections.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["recorded_by"], ["users.id"], ondelete="SET NULL"),
            sa.UniqueConstraint("student_id", "attendance_date", "period_no", name="uq_attendance_student_slot"),
        )
        op.create_index("ix_attendance_school_date", "attendance_records", ["school_id", "attendance_date"])
        op.create_index(
            "ix_attendance_section_date",
            "attendance_records",
            ["school_id", "section_id", "attendance_date", "period_no"],
        )
        op.create_index("ix_attendance_student_date", "attendance_records", ["student_id", "attendance_date"])


def _grant_new_permissions() -> None:
    """يمنح الصلاحيات الجديدة للمدارس الموجودة مسبقًا."""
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
    op.create_table(
        "staff",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("employee_no", sa.String(length=30), nullable=True),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("job_title", sa.String(length=100), nullable=True),
        sa.Column("phone", sa.String(length=30), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_staff_school_id", "staff", ["school_id"])
    op.create_index("ix_staff_school_name", "staff", ["school_id", "full_name"])

    op.create_table(
        "periods",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=50), nullable=True),
        sa.Column("start_time", sa.Time(), nullable=True),
        sa.Column("end_time", sa.Time(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("school_id", "seq", name="uq_periods_school_seq"),
    )
    op.create_index("ix_periods_school_id", "periods", ["school_id"])

    op.create_table(
        "timetable_slots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("section_id", sa.Integer(), nullable=False),
        sa.Column("day_of_week", sa.SmallInteger(), nullable=False),
        sa.Column("period_no", sa.SmallInteger(), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("staff_id", sa.Integer(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["section_id"], ["sections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["staff_id"], ["staff.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("section_id", "day_of_week", "period_no", name="uq_timetable_section_slot"),
    )
    op.create_index("ix_timetable_school_id", "timetable_slots", ["school_id"])
    op.create_index("ix_timetable_section_id", "timetable_slots", ["section_id"])
    op.create_index(
        "ix_timetable_teacher_slot",
        "timetable_slots",
        ["school_id", "academic_year_id", "day_of_week", "period_no", "staff_id"],
    )

    _create_attendance_table()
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

    op.drop_table("attendance_records")

    op.drop_index("ix_timetable_teacher_slot", table_name="timetable_slots")
    op.drop_index("ix_timetable_section_id", table_name="timetable_slots")
    op.drop_index("ix_timetable_school_id", table_name="timetable_slots")
    op.drop_table("timetable_slots")

    op.drop_index("ix_periods_school_id", table_name="periods")
    op.drop_table("periods")

    op.drop_index("ix_staff_school_name", table_name="staff")
    op.drop_index("ix_staff_school_id", table_name="staff")
    op.drop_table("staff")
