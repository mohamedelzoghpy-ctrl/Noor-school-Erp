from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.core import TimestampMixin


class FeeItem(TimestampMixin, Base):
    """بند رسوم: مبلغ ثابت يُضاف إلى فاتورة الطالب.

    إن وُجد grade_level_id فلا يُستورد إلا لطلاب ذلك الصف.
    إن وُجد section_id فلا يُستورد إلا لطلاب ذلك القسم.
    التكرار (is_recurring) يعني أن البند يُضاف كل فصل دراسي.
    """

    __tablename__ = "fee_items"
    __table_args__ = (
        UniqueConstraint("school_id", "name", name="uq_fee_items_school_name"),
        Index("ix_fee_items_school_id", "school_id"),
        Index("ix_fee_items_grade_level_id", "grade_level_id"),
        Index("ix_fee_items_section_id", "section_id"),
        Index("ix_fee_items_school_year", "school_id", "academic_year_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    grade_level_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("grade_levels.id", ondelete="SET NULL"), nullable=True
    )
    section_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sections.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    is_recurring: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class FeePlan(TimestampMixin, Base):
    """خطة رسوم: مجموعة بنود تُطبَّق على صف أو قسم كامل."""

    __tablename__ = "fee_plans"
    __table_args__ = (
        UniqueConstraint("school_id", "academic_year_id", "name", name="uq_fee_plans_school_name"),
        Index("ix_fee_plans_school_id", "school_id"),
        Index("ix_fee_plans_grade_level_id", "grade_level_id"),
        Index("ix_fee_plans_section_id", "section_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    grade_level_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("grade_levels.id", ondelete="CASCADE"), nullable=True
    )
    section_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sections.id", ondelete="CASCADE"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    items: Mapped[list["FeePlanItem"]] = relationship(back_populates="plan", cascade="all, delete-orphan")


class FeePlanItem(TimestampMixin, Base):
    """بند ضمن خطة رسوم: بند من fee_items أو مبلغ مباشر."""

    __tablename__ = "fee_plan_items"
    __table_args__ = (
        UniqueConstraint("plan_id", "fee_item_id", name="uq_fee_plan_items_plan_item"),
        Index("ix_fee_plan_items_plan_id", "plan_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(
        ForeignKey("fee_plans.id", ondelete="CASCADE"), nullable=False
    )
    fee_item_id: Mapped[int] = mapped_column(
        ForeignKey("fee_items.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")

    plan: Mapped[FeePlan] = relationship(back_populates="items")


class Invoice(TimestampMixin, Base):
    """فاتورة رسوم لطالب مسجّل في سنة دراسية.

    الحالة: issued (صادرة)، paid (مدفوعة)، partially_paid (مدفوعة جزئيًا)، voided (ملغاة).
    إلغاء الفاتورة لا يحذفها ولا يحذف قيودها؛ يضيف قيودًا معاكسة ويحدّث الحالة.
    """

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint(
            "student_id", "academic_year_id", "term_id", name="uq_invoices_student_year_term"
        ),
        Index("ix_invoices_school_id", "school_id"),
        Index("ix_invoices_student_id", "student_id"),
        Index("ix_invoices_status_due", "school_id", "status", "due_date"),
        Index("ix_invoices_school_number", "school_id", "number"),
        Index("ix_invoices_school_year_term", "school_id", "academic_year_id", "term_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("enrollments.id", ondelete="CASCADE"), nullable=False
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    term_id: Mapped[int] = mapped_column(
        ForeignKey("terms.id", ondelete="CASCADE"), nullable=False
    )
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="issued", server_default="issued"
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    lines: Mapped[list["InvoiceLine"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan"
    )
    installments: Mapped[list["Installment"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan"
    )


class InvoiceLine(TimestampMixin, Base):
    """سطر فاتورة: بند رسوم بكمية وسعر للوحدة."""

    __tablename__ = "invoice_lines"
    __table_args__ = (
        Index("ix_invoice_lines_invoice_id", "invoice_id"),
        Index("ix_invoice_lines_fee_item_id", "fee_item_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False
    )
    fee_item_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("fee_items.id", ondelete="SET NULL"), nullable=True
    )
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    invoice: Mapped[Invoice] = relationship(back_populates="lines")


class Installment(TimestampMixin, Base):
    """قسط مجدول على فاتورة: تاريخ استحقاق ومبلغ ومدفوع جزئيًا."""

    __tablename__ = "installments"
    __table_args__ = (
        Index("ix_installments_invoice_id", "invoice_id"),
        Index("ix_installments_due", "school_id", "due_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0"), server_default="0"
    )

    invoice: Mapped[Invoice] = relationship(back_populates="installments")


class JournalEntry(TimestampMixin, Base):
    """سند محاسبي: قيد متوازن بصفوف دائن/مدين."""

    __tablename__ = "journal_entries"
    __table_args__ = (
        UniqueConstraint("school_id", "number", name="uq_journal_entries_school_number"),
        Index("ix_journal_entries_school_date", "school_id", "entry_date"),
        Index("ix_journal_entries_school_id", "school_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    memo: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False, default="payment", server_default="payment")
    invoice_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True
    )
    reversal_of_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )

    lines: Mapped[list["JournalLine"]] = relationship(
        back_populates="entry", cascade="all, delete-orphan"
    )


class JournalLine(TimestampMixin, Base):
    """صف في القيد: حساب، مدين (debit) أو دائن (credit)."""

    __tablename__ = "journal_lines"
    __table_args__ = (
        Index("ix_journal_lines_entry_id", "entry_id"),
        Index("ix_journal_lines_account_code", "account_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False
    )
    account_code: Mapped[str] = mapped_column(String(30), nullable=False)
    account_name: Mapped[str] = mapped_column(String(150), nullable=False)
    debit: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    credit: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))

    entry: Mapped[JournalEntry] = relationship(back_populates="lines")


class Expense(TimestampMixin, Base):
    """مصروف عام للمدرسة مع قيد محاسبي متوازن (مدين مصروفات / دائن صندوق)."""

    __tablename__ = "expenses"
    __table_args__ = (
        Index("ix_expenses_school_date", "school_id", "expense_date"),
        Index("ix_expenses_school_id", "school_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    expense_date: Mapped[date] = mapped_column(Date, nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    payment_method: Mapped[str] = mapped_column(
        String(20), nullable=False, default="cash", server_default="cash"
    )
    beneficiary: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    reference: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    journal_entry_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
