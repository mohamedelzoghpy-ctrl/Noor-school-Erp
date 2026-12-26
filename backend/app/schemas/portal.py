from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel

from app.schemas.fees import InvoiceSummaryRow


class PortalChild(BaseModel):
    student_id: int
    student_no: str
    full_name: str
    section_name: Optional[str] = None
    academic_year_name: Optional[str] = None


class PortalMeOut(BaseModel):
    children: List[PortalChild]
    online_payment_enabled: bool = False


class PortalGradeRow(BaseModel):
    subject_id: int
    subject_name: str
    weighted_score: Optional[Decimal] = None
    letter: Optional[str] = None
    is_pass: Optional[bool] = None


class PortalGradesOut(BaseModel):
    student_id: int
    full_name: str
    term_id: int
    rows: List[PortalGradeRow]


class PortalAttendanceOut(BaseModel):
    student_id: int
    full_name: str
    from_date: date
    to_date: date
    present: int = 0
    absent: int = 0
    late: int = 0
    excused: int = 0
    total: int = 0


class PortalInvoicesOut(BaseModel):
    student_id: int
    full_name: str
    academic_year_id: Optional[int] = None
    rows: List[InvoiceSummaryRow]
