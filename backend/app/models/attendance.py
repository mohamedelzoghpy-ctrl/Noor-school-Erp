from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# period_no = 0 يعني الحضور اليومي، وأي رقم أكبر يعني حصة محددة.
DAILY_PERIOD = 0


class AttendanceRecord(Base):
    """سجل حضور طالب في يوم وحصة.

    ملاحظة: جدول PostgreSQL مقسّم حسب السنة الميلادية لـ attendance_date
    (انظر الترحيل 0004)، بينما اختبارات SQLite تنشئ الجدول عاديًا.
    """

    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint(
            "student_id", "attendance_date", "period_no", name="uq_attendance_student_slot"
        ),
        Index("ix_attendance_school_date", "school_id", "attendance_date"),
        Index(
            "ix_attendance_section_date",
            "school_id",
            "section_id",
            "attendance_date",
            "period_no",
        ),
        Index("ix_attendance_student_date", "student_id", "attendance_date"),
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
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    attendance_date: Mapped[date] = mapped_column(Date, nullable=False)
    period_no: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=DAILY_PERIOD, server_default=text("0")
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    recorded_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
