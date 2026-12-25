"""الموظفون والنقل والمخزون والإشعارات: حضور وإجازات ورواتب، حافلات وخطوط، كتب وزي، إشعارات

Revision ID: 0009_staff_transport_inventory_portal
Revises: 0008_invoice_void
Create Date: 2026-12-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009_staff_transport_inventory_portal"
down_revision: Union[str, None] = "0008_invoice_void"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_PERMISSIONS = [
    ("staff.view", "staff", "عرض الموظفين"),
    ("staff.manage", "staff", "إدارة الموظفين"),
    ("payroll.view", "payroll", "عرض الرواتب"),
    ("payroll.manage", "payroll", "إدارة الرواتب"),
    ("transport.view", "transport", "عرض النقل المدرسي"),
    ("transport.manage", "transport", "إدارة النقل المدرسي"),
    ("inventory.view", "inventory", "عرض المخزون"),
    ("inventory.manage", "inventory", "إدارة المخزون"),
    ("reports.view", "reports", "عرض التقارير واللوحة"),
    ("notifications.manage", "notifications", "إرسال الإشعارات"),
    ("portal.access", "portal", "الدخول إلى بوابة ولي الأمر والطالب"),
]

ROLE_GRANTS = {
    "admin": [code for code, _, _ in NEW_PERMISSIONS],
    "registrar": [
        "staff.view",
        "transport.view",
        "transport.manage",
        "inventory.view",
        "reports.view",
    ],
    "teacher": ["staff.view"],
    "accountant": [
        "staff.view",
        "payroll.view",
        "payroll.manage",
        "inventory.view",
        "inventory.manage",
        "reports.view",
    ],
    "guardian": ["portal.access"],
}


def _timestamps() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    # الترحيل القديم: عمود version_num كان عرضه 32 حرفًا، والرقم الجديد أطول.
    op.alter_column(
        "alembic_version", "version_num", type_=sa.String(length=40), existing_type=sa.String(length=32)
    )

    op.add_column("staff", sa.Column("base_salary", sa.Numeric(12, 2), nullable=True))

    op.create_table(
        "staff_attendance",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("staff_id", sa.Integer(), nullable=False),
        sa.Column("attendance_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("notes", sa.String(length=200), nullable=True),
        sa.Column("recorded_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["staff_id"], ["staff.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recorded_by"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("staff_id", "attendance_date", name="uq_staff_attendance_staff_date"),
    )
    op.create_index("ix_staff_attendance_school_date", "staff_attendance", ["school_id", "attendance_date"])
    op.create_index("ix_staff_attendance_staff_id", "staff_attendance", ["staff_id"])

    op.create_table(
        "staff_leaves",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("staff_id", sa.Integer(), nullable=False),
        sa.Column("leave_type", sa.String(length=30), nullable=False, server_default="annual"),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("decided_by", sa.Integer(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.String(length=255), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["staff_id"], ["staff.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_staff_leaves_school_status", "staff_leaves", ["school_id", "status"])
    op.create_index("ix_staff_leaves_staff_id", "staff_leaves", ["staff_id"])

    op.create_table(
        "payroll_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("month", sa.String(length=7), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("total_net", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("journal_entry_id", sa.Integer(), nullable=True),
        sa.Column("approved_by", sa.Integer(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("school_id", "month", name="uq_payroll_runs_school_month"),
    )
    op.create_index("ix_payroll_runs_school_id", "payroll_runs", ["school_id"])

    op.create_table(
        "payroll_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("staff_id", sa.Integer(), nullable=False),
        sa.Column("base_salary", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("deductions", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("net", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("notes", sa.String(length=255), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["run_id"], ["payroll_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["staff_id"], ["staff.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("run_id", "staff_id", name="uq_payroll_items_run_staff"),
    )
    op.create_index("ix_payroll_items_run_id", "payroll_items", ["run_id"])

    op.create_table(
        "buses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("plate_no", sa.String(length=30), nullable=True),
        sa.Column("capacity", sa.Integer(), nullable=True),
        sa.Column("driver_name", sa.String(length=150), nullable=True),
        sa.Column("driver_phone", sa.String(length=30), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_buses_school_id", "buses", ["school_id"])

    op.create_table(
        "bus_routes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("bus_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("fee_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bus_id"], ["buses.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_bus_routes_school_id", "bus_routes", ["school_id"])
    op.create_index("ix_bus_routes_bus_id", "bus_routes", ["bus_id"])

    op.create_table(
        "route_stops",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("route_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("pickup_time", sa.Time(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["route_id"], ["bus_routes.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_route_stops_route_id", "route_stops", ["route_id"])

    op.create_table(
        "student_transport",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("route_id", sa.Integer(), nullable=False),
        sa.Column("stop_id", sa.Integer(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["route_id"], ["bus_routes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["stop_id"], ["route_stops.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("student_id", "academic_year_id", name="uq_student_transport_student_year"),
    )
    op.create_index("ix_student_transport_school_id", "student_transport", ["school_id"])
    op.create_index("ix_student_transport_route_id", "student_transport", ["route_id"])

    op.create_table(
        "inventory_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False, server_default="book"),
        sa.Column("sku", sa.String(length=50), nullable=True),
        sa.Column("unit", sa.String(length=30), nullable=False, server_default="قطعة"),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("stock_qty", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reorder_level", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("school_id", "name", name="uq_inventory_items_school_name"),
    )
    op.create_index("ix_inventory_items_school_id", "inventory_items", ["school_id"])
    op.create_index("ix_inventory_items_school_category", "inventory_items", ["school_id", "category"])

    op.create_table(
        "stock_movements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("movement_type", sa.String(length=10), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("reference", sa.String(length=100), nullable=True),
        sa.Column("student_id", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["item_id"], ["inventory_items.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_stock_movements_school_created", "stock_movements", ["school_id", "created_at"])
    op.create_index("ix_stock_movements_item_id", "stock_movements", ["item_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("category", sa.String(length=30), nullable=False, server_default="general"),
        sa.Column("entity_type", sa.String(length=30), nullable=True),
        sa.Column("entity_id", sa.String(length=64), nullable=True),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_notifications_user_created", "notifications", ["user_id", "created_at"])
    op.create_index("ix_notifications_school_id", "notifications", ["school_id"])

    _grant_new_permissions()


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


def downgrade() -> None:
    bind = op.get_bind()
    permissions = sa.table("permissions", sa.column("id"), sa.column("code"))
    role_permissions = sa.table("role_permissions", sa.column("permission_id"))
    codes = [code for code, _, _ in NEW_PERMISSIONS]
    permission_ids = [
        row[0]
        for row in bind.execute(
            sa.select(permissions.c.id).where(permissions.c.code.in_(codes))
        ).all()
    ]
    if permission_ids:
        bind.execute(role_permissions.delete().where(role_permissions.c.permission_id.in_(permission_ids)))
        bind.execute(permissions.delete().where(permissions.c.id.in_(permission_ids)))

    op.drop_table("notifications")
    op.drop_table("stock_movements")
    op.drop_table("inventory_items")
    op.drop_table("student_transport")
    op.drop_table("route_stops")
    op.drop_table("bus_routes")
    op.drop_table("buses")
    op.drop_table("payroll_items")
    op.drop_table("payroll_runs")
    op.drop_table("staff_leaves")
    op.drop_table("staff_attendance")
    op.drop_column("staff", "base_salary")
    op.alter_column(
        "alembic_version", "version_num", type_=sa.String(length=32), existing_type=sa.String(length=40)
    )
