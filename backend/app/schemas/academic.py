from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _DateRangeMixin(BaseModel):
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def check_dates(self):
        if self.end_date < self.start_date:
            raise ValueError("تاريخ النهاية يجب أن يكون في نفس تاريخ البداية أو بعده")
        return self


# ---------------------------------------------------------------- السنة الدراسية
class AcademicYearCreate(_DateRangeMixin):
    name: str = Field(min_length=1, max_length=100)
    is_active: bool = False


class AcademicYearUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    is_active: Optional[bool] = None


class AcademicYearOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    name: str
    start_date: date
    end_date: date
    is_active: bool


# ---------------------------------------------------------------- الفصل الدراسي
class TermCreate(_DateRangeMixin):
    name: str = Field(min_length=1, max_length=100)
    seq: int = Field(default=1, ge=1)
    weight: float = Field(default=100, gt=0)


class TermUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    seq: Optional[int] = Field(default=None, ge=1)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    weight: Optional[float] = Field(default=None, gt=0)


class TermOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    academic_year_id: int
    name: str
    seq: int
    start_date: date
    end_date: date
    weight: float


# ---------------------------------------------------------------- الصف الدراسي
class GradeLevelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    seq: int = Field(default=0, ge=0)


class GradeLevelUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    seq: Optional[int] = Field(default=None, ge=0)


class GradeLevelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    name: str
    seq: int


# ---------------------------------------------------------------- القسم
class SectionCreate(BaseModel):
    academic_year_id: int
    grade_level_id: int
    name: str = Field(min_length=1, max_length=100)
    capacity: Optional[int] = Field(default=None, ge=1, le=200)


class SectionUpdate(BaseModel):
    grade_level_id: Optional[int] = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    capacity: Optional[int] = Field(default=None, ge=1, le=200)


class SectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    academic_year_id: int
    grade_level_id: int
    name: str
    capacity: Optional[int] = None


# ---------------------------------------------------------------- المادة
class SubjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    code: Optional[str] = Field(default=None, max_length=30)
    grade_level_id: Optional[int] = None
    weekly_periods: int = Field(default=0, ge=0, le=60)
    max_mark: float = Field(default=100, gt=0, le=1000)
    pass_mark: float = Field(default=50, ge=0, le=1000)

    @model_validator(mode="after")
    def check_marks(self):
        if self.pass_mark > self.max_mark:
            raise ValueError("درجة النجاح لا يمكن أن تتجاوز الدرجة العظمى")
        return self


class SubjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    code: Optional[str] = Field(default=None, max_length=30)
    grade_level_id: Optional[int] = None
    weekly_periods: Optional[int] = Field(default=None, ge=0, le=60)
    max_mark: Optional[float] = Field(default=None, gt=0, le=1000)
    pass_mark: Optional[float] = Field(default=None, ge=0, le=1000)


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    grade_level_id: Optional[int] = None
    name: str
    code: Optional[str] = None
    weekly_periods: int
    max_mark: float
    pass_mark: float
