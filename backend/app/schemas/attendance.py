from __future__ import annotations

from datetime import date
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

AttendanceStatus = Literal["present", "absent", "late", "excused"]


class AttendanceEntryIn(BaseModel):
    student_id: int
    status: AttendanceStatus
    reason: Optional[str] = Field(default=None, max_length=200)


class AttendanceSaveRequest(BaseModel):
    section_id: int
    attendance_date: date
    period_no: int = Field(default=0, ge=0, le=20)
    records: List[AttendanceEntryIn] = Field(default_factory=list, max_length=200)


class AttendanceSheetRow(BaseModel):
    student_id: int
    student_no: str
    full_name: str
    roll_no: Optional[str] = None
    status: Optional[AttendanceStatus] = None
    reason: Optional[str] = None


class AttendanceSheet(BaseModel):
    section_id: int
    attendance_date: date
    period_no: int
    items: List[AttendanceSheetRow]


class AttendanceSaveResponse(BaseModel):
    saved: int
    section_id: int
    attendance_date: date
    period_no: int


class AttendanceSummaryRow(BaseModel):
    student_id: int
    student_no: str
    full_name: str
    present: int = 0
    absent: int = 0
    late: int = 0
    excused: int = 0
    total: int = 0
