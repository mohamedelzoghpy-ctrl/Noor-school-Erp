from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

AssessmentType = Literal["exam", "quiz", "project", "assignment", "oral", "practical"]


# ---------------------------------------------------------------- فئات التقييم
class CategoryCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    seq: int = Field(default=1, ge=1, le=100)
    weight: Decimal = Field(default=Decimal("100"), ge=0, le=100)


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    academic_year_id: int
    term_id: int
    name: str
    seq: int
    weight: Decimal


# ---------------------------------------------------------------- الاختبارات
class AssessmentCreate(BaseModel):
    category_id: int
    subject_id: int
    name: str = Field(min_length=2, max_length=200)
    code: Optional[str] = Field(default=None, max_length=30)
    assessment_type: AssessmentType = "exam"
    max_mark: Decimal = Field(default=Decimal("100"), ge=0)
    pass_mark: Decimal = Field(default=Decimal("50"), ge=0)
    is_published: bool = False
    assessment_date: Optional[date] = None

    @field_validator("pass_mark", "max_mark")
    @classmethod
    def _pass_under_max(cls, value: Decimal, info) -> Decimal:
        if "max_mark" in info.data and value > info.data["max_mark"]:
            raise ValueError("درجة النجاح لا يمكن أن تتجاوز الدرجة العظمى")
        return value


class AssessmentUpdate(BaseModel):
    category_id: Optional[int] = None
    subject_id: Optional[int] = None
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    code: Optional[str] = Field(default=None, max_length=30)
    assessment_type: Optional[AssessmentType] = None
    max_mark: Optional[Decimal] = Field(default=None, ge=0)
    pass_mark: Optional[Decimal] = Field(default=None, ge=0)
    is_published: Optional[bool] = None
    assessment_date: Optional[date] = None


class AssessmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    academic_year_id: int
    term_id: int
    category_id: int
    subject_id: int
    code: Optional[str] = None
    name: str
    assessment_type: str
    max_mark: Decimal
    pass_mark: Decimal
    is_published: bool
    assessment_date: Optional[date] = None


class AssessmentEntryIn(BaseModel):
    """درجة طالب في اختبار واحدة."""

    student_id: int
    score: Optional[Decimal] = Field(default=None, ge=0)
    comments: Optional[str] = Field(default=None, max_length=255)


class AssessmentGradeSaveRequest(BaseModel):
    entries: List[AssessmentEntryIn] = Field(default_factory=list, max_length=500)


class AssessmentGradeEntryOut(BaseModel):
    student_id: int
    student_no: str
    full_name: str
    score: Optional[Decimal] = None
    comments: Optional[str] = None


class AssessmentGradesOut(BaseModel):
    assessment: AssessmentOut
    entries: List[AssessmentGradeEntryOut]


class GradeSheetOut(BaseModel):
    student_id: int
    student_no: str
    full_name: str
    section_id: Optional[int] = None
    assessments: Dict[int, Optional[Decimal]] = Field(default_factory=dict)
    total: Optional[Decimal] = None
    max_total: Optional[Decimal] = None



# ---------------------------------------------------------------- توزيع التقديرات
class GradeConfigCreate(BaseModel):
    name: str = Field(min_length=2, max_length=50)
    min_score: Decimal = Field(ge=0)
    max_score: Decimal = Field(ge=0)
    letter: str = Field(min_length=1, max_length=10)
    label_ar: Optional[str] = Field(default=None, max_length=100)

    @field_validator("max_score", "min_score")
    @classmethod
    def _within_100(cls, value: Decimal, info) -> Decimal:
        if value > 100:
            raise ValueError("التقديرات لا يمكن أن تتجاوز 100")
        if "min_score" in info.data and info.data["min_score"] > value:
            raise ValueError("الحد الأدنى يجب أن يكون لا يزيد عن الحد الأعلى")
        return value


class GradeConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    min_score: Decimal
    max_score: Decimal
    letter: str
    label_ar: Optional[str] = None



# ---------------------------------------------------------------- نتائج الفصل
class TermResultRow(BaseModel):
    student_id: int
    student_no: str
    full_name: str
    subject_id: int
    subject_name: str
    weighted_score: Optional[Decimal] = None
    letter: Optional[str] = None
    is_pass: Optional[bool] = None


class TermResultsOut(BaseModel):
    academic_year_id: int
    term_id: int
    subject_id: Optional[int] = None
    total: int = 0
    page: int = 1
    page_size: int = 100
    rows: List[TermResultRow] = Field(default_factory=list)


class RecalculateResponse(BaseModel):
    academic_year_id: int
    term_id: int
    updated: int
    missing_grades: int