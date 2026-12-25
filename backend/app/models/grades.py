from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.core import TimestampMixin

JSONType = JSON().with_variant(JSONB, "postgresql")


class AssessmentCategory(TimestampMixin, Base):
    """فئة تقييم: امتحان، واجب، مشروع... مع وزنها في الفصل.

    تصحيح وزنات الفصل يتطلب إعادة حساب النتائج.
    """

    __tablename__ = "assessment_categories"
    __table_args__ = (
        UniqueConstraint("school_id", "academic_year_id", "term_id", "name", name="uq_cat_year_term_name"),
        Index("ix_categories_school_id", "school_id"),
        Index("ix_categories_term_id", "academic_year_id", "term_id"),
        Index("ix_categories_term_order", "academic_year_id", "term_id", "seq"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    term_id: Mapped[int] = mapped_column(
        ForeignKey("terms.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    weight: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("100"), server_default="100"
    )


class Assessment(TimestampMixin, Base):
    """اختبار أو مهمة بدرجة عظمى معينة، داخل فئة."""

    __tablename__ = "assessments"
    __table_args__ = (
        UniqueConstraint("school_id", "category_id", "code", name="uq_assessment_category_code"),
        Index("ix_assessments_category_id", "category_id"),
        Index("ix_assessments_school_id", "school_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    term_id: Mapped[int] = mapped_column(
        ForeignKey("terms.id", ondelete="CASCADE"), nullable=False
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("assessment_categories.id", ondelete="CASCADE"), nullable=False
    )
    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    assessment_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="exam", server_default="exam"
    )
    max_mark: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("100"), server_default="100"
    )
    pass_mark: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("50"), server_default="50"
    )
    is_published: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    assessment_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Grade(TimestampMixin, Base):
    """درجة طالب في اختبار أو مهمة.

    درجة لكل طالب ومادة واختبار. الحفظ الجماعي يحدّث السجل الموجود
    ولا يضيف تكرارًا.
    """

    __tablename__ = "grades"
    __table_args__ = (
        UniqueConstraint("student_id", "assessment_id", name="uq_grade_student_assessment"),
        Index("ix_grades_student_id", "student_id"),
        Index("ix_grades_assessment_id", "assessment_id"),
        Index("ix_grades_student_subject", "student_id", "subject_id"),
        Index("ix_grades_school_term_student", "school_id", "term_id", "student_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    term_id: Mapped[int] = mapped_column(
        ForeignKey("terms.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False
    )
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), nullable=False
    )
    score: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 2), nullable=True)
    comments: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class GradeConfig(TimestampMixin, Base):
    """تقسيم النسبة المئوية إلى تقديرات دراسية (A، B...)."""

    __tablename__ = "grade_configs"
    __table_args__ = (
        UniqueConstraint("school_id", "name", name="uq_grade_configs_school_name"),
        Index("ix_grade_configs_school_id", "school_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    min_score: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    max_score: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    letter: Mapped[str] = mapped_column(String(10), nullable=False)
    label_ar: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)


class TermResult(TimestampMixin, Base):
    """نتيجة الطالب في مادة داخل فصل: الدرجة المرجّحة والعلامة والتقدير."""

    __tablename__ = "term_results"
    __table_args__ = (
        UniqueConstraint(
            "student_id", "subject_id", "term_id", name="uq_term_result_student_subject_term"
        ),
        Index("ix_term_results_student_id", "student_id"),
        Index("ix_term_results_school_term", "school_id", "term_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    term_id: Mapped[int] = mapped_column(
        ForeignKey("terms.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False
    )
    weighted_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 2), nullable=True)
    letter: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    is_pass: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    calculations: Mapped[Optional[dict[str, object]]] = mapped_column(JSONType, nullable=True)
