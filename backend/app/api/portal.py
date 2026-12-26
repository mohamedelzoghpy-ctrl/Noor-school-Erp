from __future__ import annotations

from datetime import date, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.deps import require_permissions
from app.core.time import school_today
from app.db.session import get_db
from app.models import (
    AcademicYear,
    AttendanceRecord,
    Enrollment,
    Guardian,
    Invoice,
    Payment,
    Section,
    Student,
    StudentGuardian,
    Subject,
    Term,
    TermResult,
    User,
)
from app.schemas.fees import InvoiceSummaryRow
from app.schemas.portal import (
    PortalAttendanceOut,
    PortalChild,
    PortalGradeRow,
    PortalGradesOut,
    PortalInvoicesOut,
    PortalMeOut,
)
from app.services.payments import (
    confirm_payment,
    create_checkout,
    invoice_paid_total,
    invoice_total,
    lock_invoice_and_installments,
    online_payment_enabled,
)

router = APIRouter(prefix="/portal", tags=["portal"])

access = require_permissions("portal.access")


def _linked_students(db: Session, user: User) -> List[Student]:
    """الطلاب المرتبطون بالمستخدم الحالي (ولي أمر أو الطالب نفسه)."""
    if user.linked_type == "student" and user.linked_id is not None:
        student = db.get(Student, user.linked_id)
        if (
            student is not None
            and student.school_id == user.school_id
            and student.deleted_at is None
        ):
            return [student]
        return []

    guardian = db.scalar(
        select(Guardian).where(
            Guardian.school_id == user.school_id,
            (Guardian.user_id == user.id)
            | (
                (Guardian.id == user.linked_id)
                if user.linked_type == "guardian" and user.linked_id is not None
                else Guardian.id.is_(None)
            ),
        )
    )
    if guardian is None:
        return []
    rows = db.execute(
        select(Student)
        .join(StudentGuardian, StudentGuardian.student_id == Student.id)
        .where(
            StudentGuardian.guardian_id == guardian.id,
            Student.school_id == user.school_id,
            Student.deleted_at.is_(None),
        )
        .order_by(Student.full_name, Student.id)
    ).scalars().all()
    return list(rows)


def _allowed_student(db: Session, user: User, student_id: int) -> Student:
    for student in _linked_students(db, user):
        if student.id == student_id:
            return student
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الطالب غير موجود")


@router.get("/me", response_model=PortalMeOut)
def portal_me(user: User = Depends(access), db: Session = Depends(get_db)) -> PortalMeOut:
    """قائمة الأبناء (أو الطالب نفسه) المرتبطين بحساب البوابة."""
    children: List[PortalChild] = []
    for student in _linked_students(db, user):
        row = db.execute(
            select(Enrollment, Section, AcademicYear)
            .outerjoin(Section, Section.id == Enrollment.section_id)
            .join(AcademicYear, AcademicYear.id == Enrollment.academic_year_id)
            .where(
                Enrollment.school_id == user.school_id,
                Enrollment.student_id == student.id,
                Enrollment.status == "active",
            )
            .order_by(AcademicYear.is_active.desc(), Enrollment.id.desc())
        ).first()
        section_name = None
        year_name = None
        if row is not None:
            _, section, year = row
            section_name = section.name if section else None
            year_name = year.name
        children.append(
            PortalChild(
                student_id=student.id,
                student_no=student.student_no,
                full_name=student.full_name,
                section_name=section_name,
                academic_year_name=year_name,
            )
        )
    return PortalMeOut(children=children, online_payment_enabled=online_payment_enabled())


@router.get("/students/{student_id}/grades", response_model=PortalGradesOut)
def portal_grades(
    student_id: int,
    term_id: int = Query(...),
    user: User = Depends(access),
    db: Session = Depends(get_db),
) -> PortalGradesOut:
    student = _allowed_student(db, user, student_id)
    term = db.get(Term, term_id)
    if term is None or term.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الفصل الدراسي غير موجود")
    rows = db.execute(
        select(TermResult, Subject)
        .join(Subject, Subject.id == TermResult.subject_id)
        .where(
            TermResult.school_id == user.school_id,
            TermResult.term_id == term.id,
            TermResult.student_id == student.id,
        )
        .order_by(Subject.name, Subject.id)
    ).all()
    return PortalGradesOut(
        student_id=student.id,
        full_name=student.full_name,
        term_id=term.id,
        rows=[
            PortalGradeRow(
                subject_id=subject.id,
                subject_name=subject.name,
                weighted_score=result.weighted_score,
                letter=result.letter,
                is_pass=result.is_pass,
            )
            for result, subject in rows
        ],
    )


@router.get("/students/{student_id}/attendance", response_model=PortalAttendanceOut)
def portal_attendance(
    student_id: int,
    from_date: Optional[date] = Query(default=None),
    to_date: Optional[date] = Query(default=None),
    user: User = Depends(access),
    db: Session = Depends(get_db),
) -> PortalAttendanceOut:
    student = _allowed_student(db, user, student_id)
    end = to_date or school_today(db, user.school_id)
    start = from_date or (end - timedelta(days=30))
    if end < start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="تاريخ النهاية قبل تاريخ البداية",
        )
    counts = dict(
        db.execute(
            select(AttendanceRecord.status, func.count())
            .where(
                AttendanceRecord.school_id == user.school_id,
                AttendanceRecord.student_id == student.id,
                AttendanceRecord.attendance_date >= start,
                AttendanceRecord.attendance_date <= end,
            )
            .group_by(AttendanceRecord.status)
        ).all()
    )
    return PortalAttendanceOut(
        student_id=student.id,
        full_name=student.full_name,
        from_date=start,
        to_date=end,
        present=int(counts.get("present", 0)),
        absent=int(counts.get("absent", 0)),
        late=int(counts.get("late", 0)),
        excused=int(counts.get("excused", 0)),
        total=sum(int(value) for value in counts.values()),
    )


@router.get("/students/{student_id}/invoices", response_model=PortalInvoicesOut)
def portal_invoices(
    student_id: int,
    academic_year_id: Optional[int] = Query(default=None),
    user: User = Depends(access),
    db: Session = Depends(get_db),
) -> PortalInvoicesOut:
    student = _allowed_student(db, user, student_id)
    year_id = academic_year_id
    if year_id is None:
        year_id = db.scalar(
            select(AcademicYear.id).where(
                AcademicYear.school_id == user.school_id, AcademicYear.is_active.is_(True)
            )
        )
    elif db.scalar(
        select(AcademicYear.id).where(
            AcademicYear.school_id == user.school_id, AcademicYear.id == year_id
        )
    ) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="السنة الدراسية غير موجودة"
        )

    query = (
        select(Invoice)
        .options(selectinload(Invoice.lines), selectinload(Invoice.installments))
        .where(Invoice.school_id == user.school_id, Invoice.student_id == student.id)
    )
    if year_id is not None:
        query = query.where(Invoice.academic_year_id == year_id)
    invoices = list(db.scalars(query.order_by(Invoice.id)).all())

    rows: List[InvoiceSummaryRow] = []
    for invoice in invoices:
        total = invoice_total(invoice)
        paid = invoice_paid_total(invoice)
        rows.append(
            InvoiceSummaryRow(
                id=invoice.id,
                number=invoice.number,
                student_id=student.id,
                student_no=student.student_no,
                full_name=student.full_name,
                academic_year_id=invoice.academic_year_id,
                term_id=invoice.term_id,
                status=invoice.status,  # type: ignore[arg-type]
                total=total,
                paid_total=paid,
                due_date=invoice.due_date,
                voided_at=invoice.voided_at,
                voided_reason=invoice.voided_reason,
            )
        )
    return PortalInvoicesOut(
        student_id=student.id,
        full_name=student.full_name,
        academic_year_id=year_id,
        rows=rows,
    )


@router.post("/invoices/{invoice_id}/pay-online")
def portal_pay_online(
    invoice_id: int,
    user: User = Depends(access),
    db: Session = Depends(get_db),
) -> dict:
    if not online_payment_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="الدفع الإلكتروني غير متاح حاليًا؛ يرجى السداد في المدرسة",
        )
    invoice = lock_invoice_and_installments(db, user.school_id, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الفاتورة غير موجودة")
    # تحقق من أن الفاتورة تخص طالبًا مرتبطًا بالمستخدم
    allowed = False
    for student in _linked_students(db, user):
        if student.id == invoice.student_id:
            allowed = True
            break
    if not allowed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الفاتورة غير موجودة")
    if invoice.voided_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="لا يمكن الدفع لفاتورة ملغاة")
    try:
        payment = create_checkout(db, school_id=user.school_id, invoice=invoice, user=user)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    db.commit()
    db.refresh(payment)
    return {
        "payment_id": payment.id,
        "provider": payment.provider,
        "amount": float(payment.amount),
        "checkout_url": payment.checkout_url,
        "provider_ref": payment.provider_ref,
    }


@router.post("/payments/{provider_ref}/mock-complete")
def portal_mock_complete_payment(
    provider_ref: str,
    user: User = Depends(access),
    db: Session = Depends(get_db),
) -> dict:
    """إكمال دفع mock للتطوير فقط، عبر POST وبجلسة مالك الدفع."""
    settings = get_settings()
    if settings.environment != "development" or settings.payment_provider != "mock":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="غير متاح")
    payment = db.scalar(
        select(Payment).where(
            Payment.provider_ref == provider_ref,
            Payment.school_id == user.school_id,
        )
    )
    if payment is None or payment.created_by != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الدفع غير موجود")
    if payment.status != "completed":
        try:
            confirm_payment(db, payment=payment, actor_user_id=payment.created_by)
            db.commit()
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
            ) from exc
    return {"status": payment.status, "payment_id": payment.id}
