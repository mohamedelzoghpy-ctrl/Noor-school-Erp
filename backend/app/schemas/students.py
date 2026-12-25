from __future__ import annotations

from datetime import date, datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

StudentStatus = Literal["active", "transferred", "graduated", "withdrawn"]
Gender = Literal["male", "female"]


class GuardianCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=30)
    email: Optional[str] = Field(default=None, max_length=255)
    national_id: Optional[str] = Field(default=None, max_length=30)
    address: Optional[str] = Field(default=None, max_length=255)
    occupation: Optional[str] = Field(default=None, max_length=100)


class GuardianOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    national_id: Optional[str] = None
    address: Optional[str] = None
    occupation: Optional[str] = None


class StudentCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    student_no: Optional[str] = Field(default=None, max_length=30)
    birth_date: Optional[date] = None
    gender: Optional[Gender] = None
    national_id: Optional[str] = Field(default=None, max_length=30)
    admission_date: Optional[date] = None
    notes: Optional[str] = None


class StudentUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    student_no: Optional[str] = Field(default=None, min_length=1, max_length=30)
    birth_date: Optional[date] = None
    gender: Optional[Gender] = None
    national_id: Optional[str] = Field(default=None, max_length=30)
    status: Optional[StudentStatus] = None
    admission_date: Optional[date] = None
    notes: Optional[str] = None


class StudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    student_no: str
    full_name: str
    birth_date: Optional[date] = None
    gender: Optional[str] = None
    national_id: Optional[str] = None
    status: str
    photo_url: Optional[str] = None
    admission_date: Optional[date] = None
    notes: Optional[str] = None
    created_at: Optional[datetime] = None


class GuardianLinkOut(BaseModel):
    guardian_id: int
    full_name: str
    phone: Optional[str] = None
    relation: str
    is_primary: bool


class EnrollmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    student_id: int
    academic_year_id: int
    section_id: Optional[int] = None
    roll_no: Optional[str] = None
    status: str
    enrolled_at: datetime


class StudentDetail(StudentOut):
    guardians: List[GuardianLinkOut] = []
    enrollments: List[EnrollmentOut] = []


class LinkGuardianRequest(BaseModel):
    guardian_id: Optional[int] = None
    full_name: Optional[str] = Field(default=None, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=30)
    email: Optional[str] = Field(default=None, max_length=255)
    relation: str = Field(default="ولي أمر", max_length=30)
    is_primary: bool = False


class EnrollmentCreate(BaseModel):
    student_id: int
    academic_year_id: int
    section_id: Optional[int] = None
    roll_no: Optional[str] = Field(default=None, max_length=20)


class GuardianPortalAccountCreate(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=6, max_length=128)
    full_name: Optional[str] = Field(default=None, max_length=200)
    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=30)


class GuardianPortalAccountOut(BaseModel):
    user_id: int
    guardian_id: int
    username: str
