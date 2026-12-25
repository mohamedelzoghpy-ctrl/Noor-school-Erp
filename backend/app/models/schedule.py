from __future__ import annotations

from datetime import time
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.core import TimestampMixin


class Staff(TimestampMixin, Base):
    """المعلم/الموظف. يمكن ربطه بحساب مستخدم لاحقًا."""

    __tablename__ = "staff"
    __table_args__ = (
        Index("ix_staff_school_id", "school_id"),
        Index("ix_staff_school_name", "school_id", "full_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    employee_no: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    job_title: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    base_salary: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )


class Period(TimestampMixin, Base):
    """الحصة الدراسية: رقمها ووقتها (اختياري)."""

    __tablename__ = "periods"
    __table_args__ = (
        UniqueConstraint("school_id", "seq", name="uq_periods_school_seq"),
        Index("ix_periods_school_id", "school_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    start_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    end_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)


class TimetableSlot(TimestampMixin, Base):
    """حصة في الجدول الأسبوعي: قسم × يوم × رقم حصة ← مادة ومعلم."""

    __tablename__ = "timetable_slots"
    __table_args__ = (
        UniqueConstraint(
            "section_id", "day_of_week", "period_no", name="uq_timetable_section_slot"
        ),
        Index("ix_timetable_school_id", "school_id"),
        Index("ix_timetable_section_id", "section_id"),
        Index(
            "ix_timetable_teacher_slot",
            "school_id",
            "academic_year_id",
            "day_of_week",
            "period_no",
            "staff_id",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    section_id: Mapped[int] = mapped_column(
        ForeignKey("sections.id", ondelete="CASCADE"), nullable=False
    )
    day_of_week: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    period_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False
    )
    staff_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("staff.id", ondelete="SET NULL"), nullable=True
    )
