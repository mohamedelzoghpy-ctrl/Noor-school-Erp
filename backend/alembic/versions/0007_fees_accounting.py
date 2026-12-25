"""الرسوم والمحاسبة: بنود وخطط رسوم، فواتير وأقساط، وقيود محاسبية متوازنة

Revision ID: 0007_fees_accounting
Revises: 0006_drop_entered_by
Create Date: 2026-12-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007_fees_accounting"
down_revision: Union[str, None] = "0006_drop_entered_by"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_PERMISSIONS = [
    ("fees.view", "fees", "عرض الرسوم والفواتير"),
    ("fees.manage", "fees", "إدارة الرسوم والفواتير"),
    ("accounting.view", "accounting", "عرض القيود المحاسبية"),
    ("accounting.manage", "accounting", "إعداد القيود المحاسبية"),
]

ROLE_GRANTS = {
    "admin": [code for code, _, _ in NEW_PERMISSIONS],
    "registrar": ["fees.view", "fees.manage"],
    "accountant": ["accounting.view", "accounting.manage", "fees.view"],
}


def _timestamps() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "fee_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("grade_level_id", sa.Integer(), nullable=True),
        sa.Column("section_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("is_recurring", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("description", sa.Text(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["grade_level_id"], ["grade_levels.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["section_id"], ["sections.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("school_id", "name", name="uq_fee_items_school_name"),
    )
    op.create_index("ix_fee_items_school_id", "fee_items", ["school_id"])
    op.create_index("ix_fee_items_grade_level_id", "fee_items", ["grade_level_id"])
    op.create_index("ix_fee_items_section_id", "fee_items", ["section_id"])

    op.create_table(
        "fee_plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("grade_level_id", sa.Integer(), nullable=True),
        sa.Column("section_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["grade_level_id"], ["grade_levels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["section_id"], ["sections.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "school_id", "academic_year_id", "name", name="uq_fee_plans_school_name"
        ),
    )
    op.create_index("ix_fee_plans_school_id", "fee_plans", ["school_id"])
    op.create_index("ix_fee_plans_grade_level_id", "fee_plans", ["grade_level_id"])
    op.create_index("ix_fee_plans_section_id", "fee_plans", ["section_id"])

    op.create_table(
        "fee_plan_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column("fee_item_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        *_timestamps(),
        sa.ForeignKeyConstraint(["plan_id"], ["fee_plans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["fee_item_id"], ["fee_items.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("plan_id", "fee_item_id", name="uq_fee_plan_items_plan_item"),
    )
    op.create_index("ix_fee_plan_items_plan_id", "fee_plan_items", ["plan_id"])

    op.create_table(
        "invoices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("enrollment_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(length=40), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="issued"),
        sa.Column("notes", sa.Text(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["enrollment_id"], ["enrollments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["term_id"], ["terms.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "student_id", "academic_year_id", "term_id", name="uq_invoices_student_year_term"
        ),
    )
    op.create_index("ix_invoices_school_id", "invoices", ["school_id"])
    op.create_index("ix_invoices_student_id", "invoices", ["student_id"])
    op.create_index("ix_invoices_status_due", "invoices", ["school_id", "status", "due_date"])

    op.create_table(
        "invoice_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("invoice_id", sa.Integer(), nullable=False),
        sa.Column("fee_item_id", sa.Integer(), nullable=True),
        sa.Column("description", sa.String(length=200), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["fee_item_id"], ["fee_items.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_invoice_lines_invoice_id", "invoice_lines", ["invoice_id"])
    op.create_index("ix_invoice_lines_fee_item_id", "invoice_lines", ["fee_item_id"])

    op.create_table(
        "installments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("invoice_id", sa.Integer(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("paid_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_installments_invoice_id", "installments", ["invoice_id"])
    op.create_index("ix_installments_due", "installments", ["school_id", "due_date"])

    op.create_table(
        "journal_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(length=40), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("memo", sa.String(length=255), nullable=True),
        sa.Column("kind", sa.String(length=30), nullable=False, server_default="payment"),
        *_timestamps(),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("school_id", "number", name="uq_journal_entries_school_number"),
    )
    op.create_index("ix_journal_entries_school_date", "journal_entries", ["school_id", "entry_date"])

    op.create_table(
        "journal_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("entry_id", sa.Integer(), nullable=False),
        sa.Column("account_code", sa.String(length=30), nullable=False),
        sa.Column("account_name", sa.String(length=150), nullable=False),
        sa.Column("debit", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("credit", sa.Numeric(14, 2), nullable=False, server_default="0"),
        *_timestamps(),
        sa.ForeignKeyConstraint(["entry_id"], ["journal_entries.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_journal_lines_entry_id", "journal_lines", ["entry_id"])
    op.create_index("ix_journal_lines_account_code", "journal_lines", ["account_code"])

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

    op.drop_table("journal_lines")
    op.drop_table("journal_entries")
    op.drop_table("installments")
    op.drop_table("invoice_lines")
    op.drop_table("invoices")
    op.drop_table("fee_plan_items")
    op.drop_table("fee_plans")
    op.drop_table("fee_items")
