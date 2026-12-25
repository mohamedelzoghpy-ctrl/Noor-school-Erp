from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

StaffAttendanceStatus = Literal["present", "absent", "late", "excused"]
LeaveStatus = Literal["pending", "approved", "rejected"]
LeaveType = Literal["annual", "sick", "unpaid", "other"]
Month = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class StaffAttendanceEntryIn(BaseModel):
    staff_id: int
    status: StaffAttendanceStatus
    notes: Optional[str] = Field(default=None, max_length=200)


class StaffAttendanceSaveRequest(BaseModel):
    attendance_date: date
    records: List[StaffAttendanceEntryIn] = Field(default_factory=list, max_length=1000)


class StaffAttendanceRow(BaseModel):
    staff_id: int
    employee_no: Optional[str] = None
    full_name: str
    job_title: Optional[str] = None
    status: Optional[StaffAttendanceStatus] = None
    notes: Optional[str] = None


class StaffAttendanceSheet(BaseModel):
    attendance_date: date
    items: List[StaffAttendanceRow]


class StaffAttendanceSaveResponse(BaseModel):
    saved: int
    attendance_date: date


class StaffLeaveCreate(BaseModel):
    staff_id: int
    leave_type: LeaveType = "annual"
    start_date: date
    end_date: date
    reason: Optional[str] = None

    @model_validator(mode="after")
    def check_dates(self):
        if self.end_date < self.start_date:
            raise ValueError("تاريخ النهاية يجب أن يكون في نفس تاريخ البداية أو بعده")
        return self


class StaffLeaveDecision(BaseModel):
    status: Literal["approved", "rejected"]
    decision_note: Optional[str] = Field(default=None, max_length=255)


class StaffLeaveOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    staff_id: int
    staff_name: Optional[str] = None
    leave_type: str
    start_date: date
    end_date: date
    reason: Optional[str] = None
    status: str
    decided_by: Optional[int] = None
    decided_at: Optional[datetime] = None
    decision_note: Optional[str] = None
    created_at: Optional[datetime] = None


class PayrollItemOut(BaseModel):
    id: int
    staff_id: int
    staff_name: Optional[str] = None
    employee_no: Optional[str] = None
    base_salary: Decimal
    bonuses: Decimal
    deductions: Decimal
    net: Decimal
    notes: Optional[str] = None


class PayrollItemUpdate(BaseModel):
    base_salary: Optional[Decimal] = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    bonuses: Optional[Decimal] = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    deductions: Optional[Decimal] = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    notes: Optional[str] = Field(default=None, max_length=255)


class PayrollRunCreate(BaseModel):
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    apply_attendance: bool = True


class PayrollRunSummary(BaseModel):
    id: int
    month: str
    status: str
    total_net: Decimal
    items_count: int
    journal_entry_id: Optional[int] = None
    approved_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class PayrollRunOut(PayrollRunSummary):
    items: List[PayrollItemOut] = []
