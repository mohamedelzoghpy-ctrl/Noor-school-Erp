from __future__ import annotations

import csv
import io
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Sequence

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.deps import require_permissions
from app.db.session import get_db
from app.models import (
    AcademicYear,
    AttendanceRecord,
    Installment,
    Invoice,
    InvoiceLine,
    Section,
    Staff,
    Student,
    Subject,
    Term,
    TermResult,
    User,
)
from app.schemas.reports import (
    AttendanceReportRow,
    AttendanceToday,
    DashboardOut,
    FeeReportOut,
    FeeReportRow,
    FeesTotals,
    ResultReportOut,
    ResultReportRow,
    SubjectSummaryRow,
)

router = APIRouter(prefix="/reports", tags=["reports"])

view = require_permissions("reports.view")


def _money(value: Decimal | int | float | None) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _csv_response(filename: str, headers: Sequence[str], rows: Sequence[Sequence[object]]) -> Response:
    """ملف CSV بترميز UTF-8 مع BOM ليفتح مباشرة في Excel."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(list(headers))
    for row in rows:
        writer.writerow(["" if value is None else str(value) for value in row])
    content = "\ufeff" + buffer.getvalue()
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _fees_totals(db: Session, school_id: int, year_id: Optional[int] = None) -> FeesTotals:
    invoice_filters = [Invoice.school_id == school_id, Invoice.status != "voided"]
    if year_id is not None:
        invoice_filters.append(Invoice.academic_year_id == year_id)

    invoiced = db.scalar(
        select(func.coalesce(func.sum(InvoiceLine.quantity * InvoiceLine.unit_price), 0))
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .where(*invoice_filters)
    ) or 0
    collected = db.scalar(
        select(func.coalesce(func.sum(Installment.paid_amount), 0))
        .join(Invoice, Invoice.id == Installment.invoice_id)
        .where(*invoice_filters)
    ) or 0

    totals_sub = (
        select(
            InvoiceLine.invoice_id.label("invoice_id"),
            func.sum(InvoiceLine.quantity * InvoiceLine.unit_price).label("total"),
        )
        .group_by(InvoiceLine.invoice_id)
        .subquery()
    )
    paid_sub = (
        select(
            Installment.invoice_id.label("invoice_id"),
            func.sum(Installment.paid_amount).label("paid"),
        )
        .group_by(Installment.invoice_id)
        .subquery()
    )
    overdue = db.scalar(
        select(func.count())
        .select_from(Invoice)
        .join(totals_sub, totals_sub.c.invoice_id == Invoice.id)
        .outerjoin(paid_sub, paid_sub.c.invoice_id == Invoice.id)
        .where(
            *invoice_filters,
            Invoice.due_date < date.today(),
            func.coalesce(totals_sub.c.total, 0) > func.coalesce(paid_sub.c.paid, 0),
        )
    ) or 0

    invoiced_dec = _money(invoiced)
    collected_dec = _money(collected)
    return FeesTotals(
        invoiced=invoiced_dec,
        collected=collected_dec,
        outstanding=_money(invoiced_dec - collected_dec),
        overdue_invoices=int(overdue),
    )


# ================================================================ لوحة المدير
@router.get("/dashboard", response_model=DashboardOut)
def dashboard(user: User = Depends(view), db: Session = Depends(get_db)) -> DashboardOut:
    students_total = db.scalar(
        select(func.count()).select_from(Student).where(
            Student.school_id == user.school_id, Student.deleted_at.is_(None)
        )
    ) or 0
    students_active = db.scalar(
        select(func.count()).select_from(Student).where(
            Student.school_id == user.school_id,
            Student.deleted_at.is_(None),
            Student.status == "active",
        )
    ) or 0
    staff_total = db.scalar(
        select(func.count()).select_from(Staff).where(
            Staff.school_id == user.school_id, Staff.is_active.is_(True)
        )
    ) or 0
    sections_total = db.scalar(
        select(func.count()).select_from(Section).where(Section.school_id == user.school_id)
    ) or 0
    active_year = db.scalar(
        select(AcademicYear.name).where(
            AcademicYear.school_id == user.school_id, AcademicYear.is_active.is_(True)
        )
    )

    today = datetime.now(timezone.utc).date()
    counts = dict(
        db.execute(
            select(AttendanceRecord.status, func.count())
            .where(
                AttendanceRecord.school_id == user.school_id,
                AttendanceRecord.attendance_date == today,
                AttendanceRecord.period_no == 0,
            )
            .group_by(AttendanceRecord.status)
        ).all()
    )
    attendance_today = AttendanceToday(
        date=today,
        present=int(counts.get("present", 0)),
        absent=int(counts.get("absent", 0)),
        late=int(counts.get("late", 0)),
        excused=int(counts.get("excused", 0)),
        total=sum(int(value) for value in counts.values()),
    )

    return DashboardOut(
        students_total=int(students_total),
        students_active=int(students_active),
        staff_total=int(staff_total),
        sections_total=int(sections_total),
        active_year=active_year,
        attendance_today=attendance_today,
        fees=_fees_totals(db, user.school_id),
    )


# ================================================================ تقرير الحضور
def _attendance_rows(
    db: Session,
    school_id: int,
    from_date: date,
    to_date: date,
    section_id: Optional[int],
) -> List[AttendanceReportRow]:
    if to_date < from_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="تاريخ النهاية قبل تاريخ البداية",
        )
    if section_id is not None:
        section = db.get(Section, section_id)
        if section is None or section.school_id != school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="القسم غير موجود")

    query = (
        select(
            AttendanceRecord.student_id,
            Student.student_no,
            Student.full_name,
            AttendanceRecord.status,
            func.count(),
        )
        .join(Student, Student.id == AttendanceRecord.student_id)
        .where(
            AttendanceRecord.school_id == school_id,
            AttendanceRecord.attendance_date >= from_date,
            AttendanceRecord.attendance_date <= to_date,
        )
    )
    if section_id is not None:
        query = query.where(AttendanceRecord.section_id == section_id)
    query = query.group_by(
        AttendanceRecord.student_id, Student.student_no, Student.full_name, AttendanceRecord.status
    )

    result: Dict[int, AttendanceReportRow] = {}
    for student_id, student_no, full_name, record_status, total in db.execute(query).all():
        row = result.get(student_id)
        if row is None:
            row = AttendanceReportRow(
                student_id=student_id, student_no=student_no, full_name=full_name
            )
            result[student_id] = row
        value = int(total)
        if record_status in ("present", "absent", "late", "excused"):
            setattr(row, record_status, getattr(row, record_status) + value)
        row.total += value
    return sorted(result.values(), key=lambda item: (item.full_name, item.student_id))


@router.get("/attendance", response_model=List[AttendanceReportRow])
def attendance_report(
    from_date: date = Query(...),
    to_date: date = Query(...),
    section_id: Optional[int] = Query(default=None),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> List[AttendanceReportRow]:
    return _attendance_rows(db, user.school_id, from_date, to_date, section_id)


@router.get("/attendance/export")
def attendance_export(
    from_date: date = Query(...),
    to_date: date = Query(...),
    section_id: Optional[int] = Query(default=None),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> Response:
    rows = _attendance_rows(db, user.school_id, from_date, to_date, section_id)
    return _csv_response(
        f"attendance-{from_date}-{to_date}.csv",
        ["student_no", "full_name", "present", "absent", "late", "excused", "total"],
        [
            (row.student_no, row.full_name, row.present, row.absent, row.late, row.excused, row.total)
            for row in rows
        ],
    )


# ================================================================ تقرير التحصيل
def _fee_report(db: Session, school_id: int, year_id: int) -> FeeReportOut:
    year = db.get(AcademicYear, year_id)
    if year is None or year.school_id != school_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="السنة الدراسية غير موجودة"
        )

    invoice_filters = [
        Invoice.school_id == school_id,
        Invoice.academic_year_id == year_id,
        Invoice.status != "voided",
    ]
    invoiced_sub = (
        select(
            Invoice.student_id.label("student_id"),
            func.sum(InvoiceLine.quantity * InvoiceLine.unit_price).label("invoiced"),
        )
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .where(*invoice_filters)
        .group_by(Invoice.student_id)
        .subquery()
    )
    paid_sub = (
        select(
            Invoice.student_id.label("student_id"),
            func.sum(Installment.paid_amount).label("paid"),
        )
        .join(Invoice, Invoice.id == Installment.invoice_id)
        .where(*invoice_filters)
        .group_by(Invoice.student_id)
        .subquery()
    )
    inv_totals = (
        select(
            InvoiceLine.invoice_id.label("invoice_id"),
            func.sum(InvoiceLine.quantity * InvoiceLine.unit_price).label("total"),
        )
        .group_by(InvoiceLine.invoice_id)
        .subquery()
    )
    invoice_paid = (
        select(
            Installment.invoice_id.label("invoice_id"),
            func.sum(Installment.paid_amount).label("paid"),
        )
        .group_by(Installment.invoice_id)
        .subquery()
    )
    overdue_sub = (
        select(Invoice.student_id.label("student_id"))
        .join(inv_totals, inv_totals.c.invoice_id == Invoice.id)
        .outerjoin(invoice_paid, invoice_paid.c.invoice_id == Invoice.id)
        .where(
            *invoice_filters,
            Invoice.due_date < date.today(),
            func.coalesce(inv_totals.c.total, 0) > func.coalesce(invoice_paid.c.paid, 0),
        )
        .distinct()
        .subquery()
    )
    overdue_flag = case((overdue_sub.c.student_id.is_not(None), 1), else_=0)

    query = (
        select(
            Student,
            func.coalesce(invoiced_sub.c.invoiced, 0),
            func.coalesce(paid_sub.c.paid, 0),
            overdue_flag,
        )
        .join(invoiced_sub, invoiced_sub.c.student_id == Student.id)
        .outerjoin(paid_sub, paid_sub.c.student_id == Student.id)
        .outerjoin(overdue_sub, overdue_sub.c.student_id == Student.id)
        .where(Student.school_id == school_id)
        .order_by(Student.full_name, Student.id)
    )

    rows: List[FeeReportRow] = []
    total_invoiced = Decimal("0")
    total_paid = Decimal("0")
    for student, invoiced, paid, overdue in db.execute(query).all():
        invoiced_dec = _money(invoiced)
        paid_dec = _money(paid)
        total_invoiced += invoiced_dec
        total_paid += paid_dec
        rows.append(
            FeeReportRow(
                student_id=student.id,
                student_no=student.student_no,
                full_name=student.full_name,
                invoiced=invoiced_dec,
                paid=paid_dec,
                outstanding=_money(invoiced_dec - paid_dec),
                overdue=bool(overdue),
            )
        )
    totals = _fees_totals(db, school_id, year_id)
    return FeeReportOut(
        academic_year_id=year_id,
        rows=rows,
        totals=totals,
    )


@router.get("/fees", response_model=FeeReportOut)
def fees_report(
    academic_year_id: int = Query(...),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> FeeReportOut:
    return _fee_report(db, user.school_id, academic_year_id)


@router.get("/fees/export")
def fees_export(
    academic_year_id: int = Query(...),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> Response:
    report = _fee_report(db, user.school_id, academic_year_id)
    return _csv_response(
        f"fees-{academic_year_id}.csv",
        ["student_no", "full_name", "invoiced", "paid", "outstanding", "overdue"],
        [
            (
                row.student_no,
                row.full_name,
                row.invoiced,
                row.paid,
                row.outstanding,
                "yes" if row.overdue else "no",
            )
            for row in report.rows
        ],
    )


# ================================================================ تقرير النتائج
def _result_report(db: Session, school_id: int, term_id: int) -> ResultReportOut:
    term = db.get(Term, term_id)
    if term is None or term.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الفصل الدراسي غير موجود")

    rows_db = db.execute(
        select(TermResult, Student, Subject)
        .join(Student, Student.id == TermResult.student_id)
        .join(Subject, Subject.id == TermResult.subject_id)
        .where(TermResult.school_id == school_id, TermResult.term_id == term_id)
        .order_by(Student.full_name, Student.id, Subject.name, Subject.id)
    ).all()

    rows: List[ResultReportRow] = []
    subject_stats: Dict[int, dict] = {}
    for result, student, subject in rows_db:
        rows.append(
            ResultReportRow(
                student_id=student.id,
                student_no=student.student_no,
                full_name=student.full_name,
                subject_id=subject.id,
                subject_name=subject.name,
                weighted_score=result.weighted_score,
                letter=result.letter,
                is_pass=result.is_pass,
            )
        )
        stats = subject_stats.setdefault(
            subject.id,
            {"name": subject.name, "students": 0, "pass": 0, "fail": 0, "scores": []},
        )
        if result.weighted_score is not None:
            stats["students"] += 1
            stats["scores"].append(float(result.weighted_score))
            if result.is_pass:
                stats["pass"] += 1
            else:
                stats["fail"] += 1

    subjects = [
        SubjectSummaryRow(
            subject_id=subject_id,
            subject_name=stats["name"],
            students=stats["students"],
            pass_count=stats["pass"],
            fail_count=stats["fail"],
            average=(
                _money(sum(stats["scores"]) / len(stats["scores"])) if stats["scores"] else None
            ),
        )
        for subject_id, stats in sorted(subject_stats.items(), key=lambda item: item[1]["name"])
    ]
    return ResultReportOut(term_id=term_id, rows=rows, subjects=subjects)


@router.get("/results", response_model=ResultReportOut)
def results_report(
    term_id: int = Query(...),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> ResultReportOut:
    return _result_report(db, user.school_id, term_id)


@router.get("/results/export")
def results_export(
    term_id: int = Query(...),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> Response:
    report = _result_report(db, user.school_id, term_id)
    return _csv_response(
        f"results-{term_id}.csv",
        ["student_no", "full_name", "subject", "score", "letter", "pass"],
        [
            (
                row.student_no,
                row.full_name,
                row.subject_name,
                row.weighted_score,
                row.letter,
                "" if row.is_pass is None else ("yes" if row.is_pass else "no"),
            )
            for row in report.rows
        ],
    )
