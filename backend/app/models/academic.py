from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.core import TimestampMixin


class AcademicYear(TimestampMixin, Base):
    """السنة الدراسية. سنة نشطة واحدة على الأكثر لكل مدرسة."""

    __tablename__ = "academic_years"
    __table_args__ = (
        UniqueConstraint("school_id", "name", name="uq_academic_years_school_name"),
        Index("ix_academic_years_school_id", "school_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


class Term(TimestampMixin, Base):
    """فصل دراسي داخل السنة (الفصل الأول، الثاني...)."""

    __tablename__ = "terms"
    __table_args__ = (
        UniqueConstraint("academic_year_id", "seq", name="uq_terms_year_seq"),
        Index("ix_terms_school_id", "school_id"),
        Index("ix_terms_academic_year_id", "academic_year_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    weight: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("100"), server_default="100"
    )


class GradeLevel(TimestampMixin, Base):
    """الصف الدراسي: الأول، الثاني..."""

    __tablename__ = "grade_levels"
    __table_args__ = (
        UniqueConstraint("school_id", "name", name="uq_grade_levels_school_name"),
        Index("ix_grade_levels_school_id", "school_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class Section(TimestampMixin, Base):
    """القسم/الشعبة داخل صف وسنة دراسية (مثل: الأول أ)."""

    __tablename__ = "sections"
    __table_args__ = (
        UniqueConstraint(
            "academic_year_id", "grade_level_id", "name", name="uq_sections_year_level_name"
        ),
        Index("ix_sections_school_id", "school_id"),
        Index("ix_sections_academic_year_id", "academic_year_id"),
        Index("ix_sections_grade_level_id", "grade_level_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    grade_level_id: Mapped[int] = mapped_column(
        ForeignKey("grade_levels.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    capacity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class Subject(TimestampMixin, Base):
    """المادة الدراسية."""

    __tablename__ = "subjects"
    __table_args__ = (
        UniqueConstraint("school_id", "name", name="uq_subjects_school_name"),
        Index("ix_subjects_school_id", "school_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    grade_level_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("grade_levels.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    weekly_periods: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    max_mark: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("100"), server_default="100"
    )
    pass_mark: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("50"), server_default="50"
    )
