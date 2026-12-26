from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel


class AttendanceToday(BaseModel):
    date: date
    present: int = 0
    absent: int = 0
    late: int = 0
    excused: int = 0
    total: int = 0


class FeesTotals(BaseModel):
    invoiced: Decimal
    collected: Decimal
    outstanding: Decimal
    overdue_invoices: int = 0
    overdue_amount: Decimal = Decimal("0.00")
    open_invoices: int = 0
    collection_rate: float = 0.0


class DashboardAlert(BaseModel):
    kind: str
    severity: str
    message: str
    link: Optional[str] = None
    count: int = 0
    amount: Optional[Decimal] = None


class DashboardOut(BaseModel):
    students_total: int
    students_active: int
    staff_total: int
    sections_total: int
    active_year: Optional[str] = None
    attendance_today: AttendanceToday
    fees: FeesTotals
    alerts: List[DashboardAlert] = []


class AttendanceReportRow(BaseModel):
    student_id: int
    student_no: str
    full_name: str
    present: int = 0
    absent: int = 0
    late: int = 0
    excused: int = 0
    total: int = 0


class FeeReportRow(BaseModel):
    student_id: int
    student_no: str
    full_name: str
    invoiced: Decimal
    paid: Decimal
    outstanding: Decimal
    overdue: bool


class FeeReportOut(BaseModel):
    academic_year_id: int
    rows: List[FeeReportRow]
    totals: FeesTotals


class SubjectSummaryRow(BaseModel):
    subject_id: int
    subject_name: str
    students: int
    pass_count: int
    fail_count: int
    average: Optional[Decimal] = None


class ResultReportRow(BaseModel):
    student_id: int
    student_no: str
    full_name: str
    subject_id: int
    subject_name: str
    weighted_score: Optional[Decimal] = None
    letter: Optional[str] = None
    is_pass: Optional[bool] = None


class ResultReportOut(BaseModel):
    term_id: int
    rows: List[ResultReportRow]
    subjects: List[SubjectSummaryRow]
