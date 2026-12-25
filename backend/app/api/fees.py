from __future__ import annotations

import io
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.deps import require_permissions
from app.core.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, paginate, paginate_scalars, pagination_headers
from app.core.time import school_today
from app.db.session import get_db
from app.models import (
    AcademicYear,
    Enrollment,
    Expense,
    FeeItem,
    FeePlan,
    FeePlanItem,
    GradeLevel,
    Installment,
    Invoice,
    InvoiceLine,
    JournalEntry,
    JournalLine,
    School,
    Section,
    Student,
    Term,
    User,
)
from app.schemas.common import Message
from app.schemas.fees import (
    ExpenseCreate,
    ExpenseOut,
    FeeItemCreate,
    FeeItemOut,
    FeePlanCreate,
    FeePlanOut,
    InstallmentOut,
    InvoiceCreate,
    InvoiceLineIn,
    InvoiceLineOut,
    InvoiceOut,
    InvoiceSummaryRow,
    JournalEntryCreate,
    JournalEntryOut,
    JournalLineOut,
    LedgerOut,
    LedgerRow,
    TrialBalanceOut,
    TrialBalanceRow,
    VoidInvoiceRequest,
    VoidInvoiceResponse,
)
from app.services.audit import record_audit
from app.services.numbering import (
    acquire_numbering_lock,
    allocate_invoice_numbers,
    next_invoice_number,
    next_journal_number,
)
from app.services.payments import lock_invoice_and_installments

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    from fpdf import FPDF
except Exception:  # pragma: no cover
    arabic_reshaper = None
    get_display = None
    FPDF = None

_FONT_PATH = Path(__file__).resolve().parents[1] / "assets" / "NotoSansArabic-Regular.ttf"


def _ar(text: object) -> str:
    s = "" if text is None else str(text)
    if not s or arabic_reshaper is None or get_display is None:
        return s
    try:
        return str(get_display(arabic_reshaper.reshape(s)))
    except Exception:
        return s


def _pdf_base(title: str):
    if FPDF is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="مكتبة PDF غير متاحة")
    if not _FONT_PATH.exists():
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="خط PDF غير موجود")
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.add_font("Noto", "", str(_FONT_PATH))
    pdf.set_font("Noto", size=16)
    pdf.cell(0, 10, _ar(title), ln=True, align="C")
    pdf.ln(2)
    pdf.set_font("Noto", size=11)
    return pdf

router = APIRouter(tags=["fees"])

fees_view = require_permissions("fees.view")
accounting_view = require_permissions("accounting.view")
manage = require_permissions("fees.manage")
accounting_manage = require_permissions("accounting.manage")


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _get_year(db: Session, school_id: int, year_id: int) -> AcademicYear:
    year = db.get(AcademicYear, year_id)
    if year is None or year.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="السنة الدراسية غير موجودة")
    return year


def _get_term(db: Session, school_id: int, term_id: int) -> Term:
    term = db.get(Term, term_id)
    if term is None or term.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الفصل الدراسي غير موجود")
    return term


def _get_enrollment(db: Session, school_id: int, enrollment_id: int) -> Enrollment:
    enrollment = db.get(Enrollment, enrollment_id)
    if enrollment is None or enrollment.school_id != school_id or enrollment.status != "active":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="التسجيل غير موجود")
    return enrollment


def _get_student(db: Session, school_id: int, student_id: int) -> Student:
    student = db.get(Student, student_id)
    if student is None or student.school_id != school_id or student.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الطالب غير موجود")
    return student


def _get_invoice(db: Session, school_id: int, invoice_id: int) -> Invoice:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None or invoice.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الفاتورة غير موجودة")
    return invoice


def _invoice_total(lines: List[InvoiceLine]) -> Decimal:
    return _money(sum((line.quantity * line.unit_price for line in lines), Decimal("0")))


def _paid_total(invoice: Invoice) -> Decimal:
    return _money(sum((installment.paid_amount for installment in invoice.installments), Decimal("0")))


def _recalc_status(invoice: Invoice) -> str:
    total = _invoice_total(invoice.lines)
    paid = _paid_total(invoice)
    if paid <= 0:
        return "issued"
    if paid >= total:
        return "paid"
    return "partially_paid"


def _apply_status(invoice: Invoice) -> None:
    invoice.status = _recalc_status(invoice)


# ================================================================ بنود الرسوم
@router.get("/fee-items", response_model=List[FeeItemOut])
def list_fee_items(
    academic_year_id: int = Query(...),
    user: User = Depends(fees_view),
    db: Session = Depends(get_db),
) -> List[FeeItem]:
    _get_year(db, user.school_id, academic_year_id)
    return list(
        db.scalars(
            select(FeeItem)
            .where(
                FeeItem.school_id == user.school_id,
                FeeItem.academic_year_id == academic_year_id,
                FeeItem.is_active.is_(True),
            )
            .order_by(FeeItem.id)
        ).all()
    )


@router.delete("/fee-items/{item_id}", response_model=Message)
def deactivate_fee_item(
    item_id: int, user: User = Depends(manage), db: Session = Depends(get_db)
) -> Message:
    """يُعطّل بند رسوم (لا يحذفه) حتى تبقى سطور الفواتير السابقة صالحة."""
    item = db.get(FeeItem, item_id)
    if item is None or item.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="بند الرسوم غير موجود")
    if not item.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="البند معطّل بالفعل")
    item.is_active = False
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="deactivate",
        entity="fee_item",
        entity_id=str(item.id),
        after={"name": item.name},
    )
    db.commit()
    return Message(detail="تم تعطيل بند الرسوم")


@router.post("/fee-items", response_model=FeeItemOut, status_code=status.HTTP_201_CREATED)
def create_fee_item(
    payload: FeeItemCreate, user: User = Depends(manage), db: Session = Depends(get_db)
) -> FeeItem:
    _get_year(db, user.school_id, payload.academic_year_id)
    if payload.grade_level_id is not None:
        level = db.get(GradeLevel, payload.grade_level_id)
        if level is None or level.school_id != user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الصف غير موجود")
    if payload.section_id is not None:
        section = db.get(Section, payload.section_id)
        if section is None or section.school_id != user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="القسم غير موجود")

    duplicate = db.scalar(
        select(FeeItem.id).where(
            FeeItem.school_id == user.school_id,
            FeeItem.academic_year_id == payload.academic_year_id,
            FeeItem.name == payload.name,
        )
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="بند الرسوم موجود بالفعل")

    item = FeeItem(
        school_id=user.school_id,
        academic_year_id=payload.academic_year_id,
        grade_level_id=payload.grade_level_id,
        section_id=payload.section_id,
        name=payload.name,
        amount=payload.amount,
        is_recurring=payload.is_recurring,
        description=payload.description,
    )
    db.add(item)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="fee_item",
        entity_id=str(item.id),
        after={"name": item.name, "amount": str(item.amount)},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="بند الرسوم موجود بالفعل") from exc
    db.refresh(item)
    return item


# ================================================================ خطط الرسوم
@router.post("/fee-plans", response_model=FeePlanOut, status_code=status.HTTP_201_CREATED)
def create_fee_plan(
    payload: FeePlanCreate, user: User = Depends(manage), db: Session = Depends(get_db)
) -> FeePlan:
    _get_year(db, user.school_id, payload.academic_year_id)
    if payload.grade_level_id is not None:
        level = db.get(GradeLevel, payload.grade_level_id)
        if level is None or level.school_id != user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الصف غير موجود")
    if payload.section_id is not None:
        section = db.get(Section, payload.section_id)
        if section is None or section.school_id != user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="القسم غير موجود")

    duplicate = db.scalar(
        select(FeePlan.id).where(
            FeePlan.school_id == user.school_id,
            FeePlan.academic_year_id == payload.academic_year_id,
            FeePlan.name == payload.name,
        )
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="خطة الرسوم موجودة بالفعل")

    plan = FeePlan(
        school_id=user.school_id,
        academic_year_id=payload.academic_year_id,
        grade_level_id=payload.grade_level_id,
        section_id=payload.section_id,
        name=payload.name,
    )
    db.add(plan)
    db.flush()

    seen_items = set()
    for entry in payload.items:
        if entry.fee_item_id in seen_items:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="بند مكرر في الخطة")
        seen_items.add(entry.fee_item_id)
        fee_item = db.get(FeeItem, entry.fee_item_id)
        if fee_item is None or fee_item.school_id != user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="بند الرسوم غير موجود")
        if fee_item.academic_year_id != payload.academic_year_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="بند الرسوم لا يتبع السنة الدراسية للخطة",
            )
        db.add(FeePlanItem(plan_id=plan.id, fee_item_id=entry.fee_item_id, quantity=entry.quantity))

    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="fee_plan",
        entity_id=str(plan.id),
        after={"name": plan.name, "items": len(payload.items)},
    )
    db.commit()
    db.refresh(plan)
    return plan


@router.get("/fee-plans", response_model=List[FeePlanOut])
def list_fee_plans(
    academic_year_id: int = Query(...),
    user: User = Depends(fees_view),
    db: Session = Depends(get_db),
) -> List[FeePlan]:
    _get_year(db, user.school_id, academic_year_id)
    return list(
        db.scalars(
            select(FeePlan)
            .where(
                FeePlan.school_id == user.school_id,
                FeePlan.academic_year_id == academic_year_id,
            )
            .order_by(FeePlan.id)
        ).all()
    )


# ================================================================ الفواتير
def _build_invoice(
    db: Session,
    *,
    school_id: int,
    user: User,
    payload: InvoiceCreate,
) -> Invoice:
    _get_year(db, school_id, payload.academic_year_id)
    term = _get_term(db, school_id, payload.term_id)
    if term.academic_year_id != payload.academic_year_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="الفصل الدراسي لا يتبع هذه السنة الدراسية",
        )
    _get_student(db, school_id, payload.student_id)
    enrollment = _get_enrollment(db, school_id, payload.enrollment_id)
    if enrollment.student_id != payload.student_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="الطالب غير مطابق للتسجيل",
        )
    if enrollment.academic_year_id != payload.academic_year_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="التسجيل لا يتبع هذه السنة الدراسية",
        )

    if payload.due_date < payload.issue_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="تاريخ الاستحقاق لا يمكن أن يكون قبل تاريخ الصرف",
        )

    existing = db.scalar(
        select(Invoice.id).where(
            Invoice.school_id == school_id,
            Invoice.student_id == payload.student_id,
            Invoice.academic_year_id == payload.academic_year_id,
            Invoice.term_id == payload.term_id,
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="توجد فاتورة لهذا الطالب في هذا الفصل بالفعل",
        )

    invoice = Invoice(
        school_id=school_id,
        student_id=payload.student_id,
        enrollment_id=payload.enrollment_id,
        academic_year_id=payload.academic_year_id,
        term_id=payload.term_id,
        number=next_invoice_number(db, school_id, payload.academic_year_id, payload.term_id),
        issue_date=payload.issue_date,
        due_date=payload.due_date,
        status="issued",
        notes=payload.notes,
    )
    db.add(invoice)
    db.flush()

    seen_items = set()
    for line in payload.lines:
        if line.fee_item_id is not None:
            if line.fee_item_id in seen_items:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="بند مكرر في الفاتورة",
                )
            seen_items.add(line.fee_item_id)
            fee_item = db.get(FeeItem, line.fee_item_id)
            if fee_item is None or fee_item.school_id != school_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="بند الرسوم غير موجود")
            if fee_item.academic_year_id != payload.academic_year_id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="بند الرسوم لا يتبع هذه السنة الدراسية",
                )
            # إذا كان البند مقيَّدًا بصف أو صف دراسي، تحقق من صلاحية الطالب
            if fee_item.grade_level_id is not None or fee_item.section_id is not None:
                section_id = enrollment.section_id
                level_id = None
                if section_id is not None:
                    section = db.get(Section, section_id)
                    level_id = section.grade_level_id if section else None
                if fee_item.section_id is not None and fee_item.section_id != section_id:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="بند الرسوم لا ينطبق على قسم الطالب",
                    )
                if fee_item.grade_level_id is not None and fee_item.grade_level_id != level_id:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="بند الرسوم لا ينطبق على صف الطالب",
                    )
        invoice.lines.append(
            InvoiceLine(
                fee_item_id=line.fee_item_id,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
            )
        )

    total = _invoice_total(invoice.lines)
    if total <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="إجمالي الفاتورة يجب أن يكون أكبر من صفر",
        )

    if payload.installments:
        installment_total = sum((item.amount for item in payload.installments), Decimal("0"))
        if _money(installment_total) != total:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="مجموع الأقساط يجب أن يساوي إجمالي الفاتورة",
            )
        for seq, item in enumerate(payload.installments, start=1):
            if item.due_date < payload.issue_date:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="تاريخ القسط لا يمكن أن يكون قبل تاريخ الصرف",
                )
            db.add(
                Installment(
                    school_id=school_id,
                    invoice_id=invoice.id,
                    seq=seq,
                    due_date=item.due_date,
                    amount=item.amount,
                    paid_amount=Decimal("0"),
                )
            )

    record_audit(
        db,
        school_id=school_id,
        user_id=user.id,
        action="create",
        entity="invoice",
        entity_id=str(invoice.id),
        after={"number": invoice.number, "total": str(total)},
    )
    return invoice


@router.post("/invoices", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def create_invoice(
    payload: InvoiceCreate, user: User = Depends(manage), db: Session = Depends(get_db)
) -> InvoiceOut:
    invoice = _build_invoice(db, school_id=user.school_id, user=user, payload=payload)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="تعذر إنشاء الفاتورة") from exc
    db.refresh(invoice)
    return _to_out(invoice)


def _to_out(invoice: Invoice) -> InvoiceOut:
    total = _invoice_total(invoice.lines)
    paid = _paid_total(invoice)
    return InvoiceOut(
        id=invoice.id,
        number=invoice.number,
        student_id=invoice.student_id,
        enrollment_id=invoice.enrollment_id,
        academic_year_id=invoice.academic_year_id,
        term_id=invoice.term_id,
        issue_date=invoice.issue_date,
        due_date=invoice.due_date,
        status=invoice.status,  # type: ignore[arg-type]
        notes=invoice.notes,
        total=total,
        paid_total=paid,
        voided_at=invoice.voided_at,
        voided_reason=invoice.voided_reason,
        lines=[
            InvoiceLineOut(
                id=line.id,
                fee_item_id=line.fee_item_id,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                total=_money(line.quantity * line.unit_price),
            )
            for line in invoice.lines
        ],
        installments=[
            InstallmentOut(
                id=item.id,
                invoice_id=item.invoice_id,
                seq=item.seq,
                due_date=item.due_date,
                amount=item.amount,
                paid_amount=item.paid_amount,
                remaining=_money(item.amount - item.paid_amount),
            )
            for item in invoice.installments
        ],
    )


@router.get("/invoices", response_model=List[InvoiceSummaryRow])
def list_invoices(
    response: Response,
    academic_year_id: int = Query(...),
    term_id: Optional[int] = Query(default=None),
    status_: Optional[str] = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    user: User = Depends(fees_view),
    db: Session = Depends(get_db),
) -> List[InvoiceSummaryRow]:
    _get_year(db, user.school_id, academic_year_id)
    query = (
        select(Invoice, Student)
        .join(Student, Student.id == Invoice.student_id)
        .options(selectinload(Invoice.lines), selectinload(Invoice.installments))
        .where(
            Invoice.school_id == user.school_id,
            Invoice.academic_year_id == academic_year_id,
        )
    )
    if term_id is not None:
        query = query.where(Invoice.term_id == term_id)
    if status_ is not None:
        query = query.where(Invoice.status == status_)

    rows, total = paginate(db, query, page, page_size, Invoice.id)
    pagination_headers(response, total, page, page_size)
    return _invoice_summaries(rows)


def _invoice_summaries(rows) -> List[InvoiceSummaryRow]:
    result: List[InvoiceSummaryRow] = []
    for invoice, student in rows:
        result.append(
            InvoiceSummaryRow(
                id=invoice.id,
                number=invoice.number,
                student_id=student.id,
                student_no=student.student_no,
                full_name=student.full_name,
                academic_year_id=invoice.academic_year_id,
                term_id=invoice.term_id,
                status=invoice.status,  # type: ignore[arg-type]
                total=_invoice_total(invoice.lines),
                paid_total=_paid_total(invoice),
                due_date=invoice.due_date,
                voided_at=invoice.voided_at,
                voided_reason=invoice.voided_reason,
            )
        )
    return result


@router.get("/invoices/{invoice_id}", response_model=InvoiceOut)
def get_invoice(
    invoice_id: int, user: User = Depends(fees_view), db: Session = Depends(get_db)
) -> InvoiceOut:
    invoice = _get_invoice(db, user.school_id, invoice_id)
    db.refresh(invoice)
    return _to_out(invoice)


@router.get("/invoices/{invoice_id}/pdf", response_model=None)
def invoice_pdf(
    invoice_id: int,
    user: User = Depends(fees_view),
    db: Session = Depends(get_db),
):
    invoice = _get_invoice(db, user.school_id, invoice_id)
    db.refresh(invoice)
    student = db.get(Student, invoice.student_id)
    school = db.get(School, user.school_id)
    total = _invoice_total(invoice.lines)
    paid = _paid_total(invoice)

    pdf = _pdf_base(_ar("فاتورة"))
    pdf.cell(0, 8, _ar(school.name if school else ""), ln=True, align="C")
    pdf.ln(2)
    pdf.cell(0, 8, _ar(f"رقم الفاتورة: {invoice.number}"), ln=True, align="R")
    pdf.cell(0, 8, _ar(f"الطالب: {student.full_name if student else ''} ({student.student_no if student else ''})"), ln=True, align="R")
    pdf.cell(0, 8, _ar(f"تاريخ الصرف: {invoice.issue_date}   استحقاق: {invoice.due_date}"), ln=True, align="R")
    pdf.cell(0, 8, _ar(f"الحالة: {invoice.status}"), ln=True, align="R")
    pdf.ln(4)

    # جدول السطور
    pdf.set_font("Noto", size=10)
    pdf.cell(90, 8, _ar("الوصف"), border=1, align="R")
    pdf.cell(20, 8, _ar("الكمية"), border=1, align="C")
    pdf.cell(30, 8, _ar("سعر الوحدة"), border=1, align="C")
    pdf.cell(30, 8, _ar("الإجمالي"), border=1, align="C")
    pdf.ln()
    for line in invoice.lines:
        line_total = _money(line.quantity * line.unit_price)
        pdf.cell(90, 8, _ar(line.description or ""), border=1, align="R")
        pdf.cell(20, 8, _ar(str(line.quantity)), border=1, align="C")
        pdf.cell(30, 8, _ar(str(line.unit_price)), border=1, align="C")
        pdf.cell(30, 8, _ar(str(line_total)), border=1, align="C")
        pdf.ln()
    pdf.ln(2)
    pdf.set_font("Noto", size=11)
    pdf.cell(0, 8, _ar(f"الإجمالي: {total}"), ln=True, align="R")
    pdf.cell(0, 8, _ar(f"المدفوع: {paid}"), ln=True, align="R")
    pdf.cell(0, 8, _ar(f"المتبقي: {_money(total - paid)}"), ln=True, align="R")

    if invoice.installments:
        pdf.ln(2)
        pdf.cell(0, 8, _ar("الأقساط:"), ln=True, align="R")
        pdf.set_font("Noto", size=10)
        for item in invoice.installments:
            pdf.cell(
                0,
                7,
                _ar(f"{item.seq}. {item.due_date} — {item.amount} (مدفوع {item.paid_amount})"),
                ln=True,
                align="R",
            )

    buf = io.BytesIO()
    pdf.output(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="invoice-{invoice.number}.pdf"'},
    )


@router.post("/invoices/{invoice_id}/pay", response_model=InvoiceOut)
def pay_invoice(
    invoice_id: int,
    amount: Optional[Decimal] = Query(default=None, gt=0),
    method: str = Query(default="cash", max_length=30),
    user: User = Depends(accounting_manage),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    """يسجّل استلام دفع ويضيف قيدًا محاسبيًا متوازنًا (صندوق/بنك مقابل ذمة).

    إن لم تُمرَّر قيمة، يُحسب المبلغ المتبقي للفاتورة.
    """
    # Row lock serializes concurrent payments/voids on the same invoice.
    invoice = lock_invoice_and_installments(db, user.school_id, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الفاتورة غير موجودة")
    if invoice.voided_at is not None or invoice.status == "voided":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="لا يمكن تسجيل دفع على فاتورة ملغاة",
        )
    total = _invoice_total(invoice.lines)
    paid = _paid_total(invoice)
    remaining = _money(total - paid)
    if amount is not None and amount > remaining:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="المبلغ أكبر من المبلغ المتبقي",
        )
    if amount is None:
        amount = remaining
    if amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="لا يوجد مبلغ متوقع للدفع",
        )

    # إن لم توجد أقساط، أنشئ قسطًا واحدًا بقيمة إجمالي الفاتورة
    if not invoice.installments:
        db.add(
            Installment(
                school_id=user.school_id,
                invoice_id=invoice.id,
                seq=1,
                due_date=invoice.due_date,
                amount=total,
                paid_amount=Decimal("0"),
            )
        )
        db.flush()
        db.refresh(invoice)
    # اكمل الأقساط بالترتيب حسب تاريخ الاستحقاق
    installments = sorted(invoice.installments, key=lambda item: (item.due_date, item.seq))
    to_allocate = amount
    for item in installments:
        if to_allocate <= 0:
            break
        gap = _money(item.amount - item.paid_amount)
        if gap <= 0:
            continue
        applied = _money(min(gap, to_allocate))
        item.paid_amount = _money(item.paid_amount + applied)
        to_allocate = _money(to_allocate - applied)

    _apply_status(invoice)

    # قيد محاسبي متوازن: مدين صندوق/بنك، دائن ذمة طالب
    entry = JournalEntry(
        school_id=user.school_id,
        number=next_journal_number(db, user.school_id),
        entry_date=school_today(db, user.school_id),
        kind="payment",
        memo=f"دفع فاتورة {invoice.number}",
        invoice_id=invoice.id,
        lines=[
            JournalLine(
                account_code="1000",
                account_name="صندوق البنك",
                debit=amount,
                credit=Decimal("0"),
            ),
            JournalLine(
                account_code="1100",
                account_name="ذمة العملاء",
                debit=Decimal("0"),
                credit=amount,
            ),
        ],
    )
    db.add(entry)
    db.flush()
    _assert_balanced(entry)

    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="payment",
        entity="invoice",
        entity_id=str(invoice.id),
        after={"amount": str(amount), "method": method, "status": invoice.status},
    )
    db.commit()
    db.refresh(invoice)
    return _to_out(invoice)


def _invoice_payment_entries(
    db: Session, school_id: int, invoice_id: int
) -> list[JournalEntry]:
    """قيود الدفع المرتبطة بالفاتورة."""
    return list(
        db.scalars(
            select(JournalEntry)
            .where(
                JournalEntry.school_id == school_id,
                JournalEntry.invoice_id == invoice_id,
                JournalEntry.kind == "payment",
            )
            .order_by(JournalEntry.id)
        ).all()
    )


@router.post("/invoices/{invoice_id}/void", response_model=VoidInvoiceResponse)
def void_invoice(
    invoice_id: int,
    payload: VoidInvoiceRequest,
    user: User = Depends(accounting_manage),
    db: Session = Depends(get_db),
) -> VoidInvoiceResponse:
    """يلغي فاتورة ويعيد قيود دفعها محاسبيًا.

    لا يحذف الفاتورة ولا سطورها ولا أقساطها ولا قيود الدفع الأصلية.
    يضيف لكل قيد دفع قيدًا معاكسًا متوازنًا (reversal_of_id يشير إلى
    الأصل) ويصفّر الأقساط ويضع الفاتورة في حالة voided.
    """
    # Row lock serializes voids with concurrent payments/webhooks.
    invoice = lock_invoice_and_installments(db, user.school_id, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الفاتورة غير موجودة")
    if invoice.voided_at is not None or invoice.status == "voided":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="الفاتورة ملغاة مسبقًا",
        )

    payments = _invoice_payment_entries(db, user.school_id, invoice.id)
    reversed_ids: list[int] = []
    for entry in payments:
        reversal = JournalEntry(
            school_id=user.school_id,
            number=next_journal_number(db, user.school_id),
            entry_date=school_today(db, user.school_id),
            kind="reversal",
            memo=f"إلغاء فاتورة {invoice.number} (عكس {entry.number})",
            invoice_id=invoice.id,
            reversal_of_id=entry.id,
            lines=[
                JournalLine(
                    account_code=line.account_code,
                    account_name=line.account_name,
                    debit=line.credit,
                    credit=line.debit,
                )
                for line in entry.lines
            ],
        )
        db.add(reversal)
        db.flush()
        _assert_balanced(reversal)
        reversed_ids.append(reversal.id)

    for item in invoice.installments:
        item.paid_amount = Decimal("0")
    invoice.status = "voided"
    invoice.voided_at = datetime.now(timezone.utc)
    invoice.voided_reason = payload.reason

    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="void",
        entity="invoice",
        entity_id=str(invoice.id),
        after={
            "number": invoice.number,
            "reversed_entries": len(reversed_ids),
            "reason": payload.reason,
        },
    )
    db.commit()
    db.refresh(invoice)
    return VoidInvoiceResponse(invoice=_to_out(invoice), reversed_entry_ids=reversed_ids)


def _assert_balanced(entry: JournalEntry) -> None:
    debit = sum((line.debit for line in entry.lines), Decimal("0"))
    credit = sum((line.credit for line in entry.lines), Decimal("0"))
    if _money(debit) != _money(credit):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="القيد المحاسبي غير متوازن: مجموع المدين يساوي مجموع الدائن",
        )
    for line in entry.lines:
        if line.debit > 0 and line.credit > 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="صف القيد لا يمكن أن يكون مدينًا ودائنًا معًا",
            )


@router.post("/journal-entries", response_model=JournalEntryOut, status_code=status.HTTP_201_CREATED)
def create_journal_entry(
    payload: JournalEntryCreate,
    user: User = Depends(accounting_manage),
    db: Session = Depends(get_db),
) -> JournalEntryOut:
    duplicate = db.scalar(
        select(JournalEntry.id).where(
            JournalEntry.school_id == user.school_id, JournalEntry.number == payload.number
        )
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="رقم القيد مستخدم بالفعل")

    lines = [
        JournalLine(
            account_code=line.account_code,
            account_name=line.account_name,
            debit=line.debit,
            credit=line.credit,
        )
        for line in payload.lines
    ]
    entry = JournalEntry(
        school_id=user.school_id,
        number=payload.number,
        entry_date=payload.entry_date,
        kind=payload.kind,
        memo=payload.memo,
        lines=lines,
    )
    db.add(entry)
    db.flush()
    _assert_balanced(entry)

    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create_journal",
        entity="journal_entry",
        entity_id=str(entry.id),
        after={"number": entry.number, "total_debit": str(sum(line.debit for line in lines))},
    )
    db.commit()
    db.refresh(entry)
    return _journal_out(entry)


def _journal_out(entry: JournalEntry) -> JournalEntryOut:
    return JournalEntryOut(
        id=entry.id,
        number=entry.number,
        entry_date=entry.entry_date,
        kind=entry.kind,  # type: ignore[arg-type]
        memo=entry.memo,
        total_debit=_money(sum((line.debit for line in entry.lines), Decimal("0"))),
        total_credit=_money(sum((line.credit for line in entry.lines), Decimal("0"))),
        invoice_id=entry.invoice_id,
        reversal_of_id=entry.reversal_of_id,
        lines=[
            JournalLineOut(
                id=line.id,
                account_code=line.account_code,
                account_name=line.account_name,
                debit=line.debit,
                credit=line.credit,
            )
            for line in entry.lines
        ],
    )


@router.get("/journal-entries", response_model=List[JournalEntryOut])
def list_journal_entries(
    response: Response,
    academic_year_id: Optional[int] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    user: User = Depends(accounting_view),
    db: Session = Depends(get_db),
) -> List[JournalEntryOut]:
    query = (
        select(JournalEntry)
        .options(selectinload(JournalEntry.lines))
        .where(JournalEntry.school_id == user.school_id)
    )
    if academic_year_id is not None:
        # تاريخ الإدخال داخل السنة
        year = _get_year(db, user.school_id, academic_year_id)
        query = query.where(
            JournalEntry.entry_date >= year.start_date,
            JournalEntry.entry_date <= year.end_date,
        )
    rows, total = paginate_scalars(db, query, page, page_size, JournalEntry.id)
    pagination_headers(response, total, page, page_size)
    return [_journal_out(entry) for entry in rows]


# ================================================================ إنشاء فواتير جماعيًا من خطة رسوم
BULK_INVOICE_CHUNK = 500


def _line_error(fee_item: FeeItem, enrollment: Enrollment, grade_level_id: Optional[int]) -> Optional[str]:
    if fee_item.section_id is not None and fee_item.section_id != enrollment.section_id:
        return "بند الرسوم لا ينطبق على قسم الطالب"
    if fee_item.grade_level_id is not None and fee_item.grade_level_id != grade_level_id:
        return "بند الرسوم لا ينطبق على صف الطالب"
    return None


@router.post("/invoices/bulk-from-plan")
def bulk_invoices_from_plan(
    academic_year_id: int = Query(...),
    term_id: int = Query(...),
    fee_plan_id: int = Query(...),
    section_id: Optional[int] = Query(default=None),
    due_date: Optional[date] = Query(default=None),
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> dict:
    """ينشئ فواتير لكل الطلاب المؤهلين لخطة رسوم.

    يحترم نطاق الخطة (الصف/القسم) ويتحقق من أهلية كل بند لكل طالب بنفس قواعد
    الفاتورة الفردية (`_build_invoice`)، بما فيها التواريخ وتفرد الفاتورة.

    الأداء: تُقرأ البيانات المرجعية مرة واحدة، وتُنشأ الفواتير على دفعات
    (500 لكل دفعة) بأرقام تُحجز تحت قفل الترقيم داخل نفس المعاملة.
    """
    _get_year(db, user.school_id, academic_year_id)
    term = _get_term(db, user.school_id, term_id)
    if term.academic_year_id != academic_year_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="الفصل الدراسي لا يتبع هذه السنة الدراسية",
        )
    plan = db.get(FeePlan, fee_plan_id)
    if plan is None or plan.school_id != user.school_id or plan.academic_year_id != academic_year_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="خطة الرسوم غير موجودة")
    plan_items = list(
        db.scalars(
            select(FeePlanItem).where(FeePlanItem.plan_id == plan.id).order_by(FeePlanItem.id)
        ).all()
    )
    if not plan_items:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="الخطة لا تحتوي بنودًا")

    issue_date = school_today(db, user.school_id)
    effective_due_date = due_date or issue_date
    if effective_due_date < issue_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="تاريخ الاستحقاق لا يمكن أن يكون قبل تاريخ الصرف",
        )

    # Preload every fee item referenced by the plan in one query.
    plan_fee_item_ids = sorted({pi.fee_item_id for pi in plan_items})
    loaded_items = {
        item.id: item
        for item in db.scalars(
            select(FeeItem).where(
                FeeItem.school_id == user.school_id,
                FeeItem.id.in_(plan_fee_item_ids),
            )
        ).all()
    }
    fee_items: dict[int, FeeItem] = {}
    for pi in plan_items:
        fee_item = loaded_items.get(pi.fee_item_id)
        if fee_item is None or fee_item.academic_year_id != academic_year_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="الخطة تحتوي بند رسوم غير صالح",
            )
        fee_items[pi.fee_item_id] = fee_item

    # Resolve the targeted section/grade and make sure the plan scope is respected.
    section_level_id: Optional[int] = None
    if section_id is not None:
        target_section = db.get(Section, section_id)
        if (
            target_section is None
            or target_section.school_id != user.school_id
            or target_section.academic_year_id != academic_year_id
        ):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="القسم غير موجود")
        section_level_id = target_section.grade_level_id
    if plan.section_id is not None and section_id is not None and plan.section_id != section_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="خطة الرسوم لا تنطبق على هذا القسم",
        )
    if (
        plan.section_id is None
        and plan.grade_level_id is not None
        and section_level_id is not None
        and plan.grade_level_id != section_level_id
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="خطة الرسوم لا تنطبق على صف هذا القسم",
        )

    query = (
        select(Enrollment, Student, Section.grade_level_id)
        .join(Student, Student.id == Enrollment.student_id)
        .outerjoin(Section, Section.id == Enrollment.section_id)
        .where(
            Enrollment.school_id == user.school_id,
            Enrollment.academic_year_id == academic_year_id,
            Enrollment.status == "active",
            Student.deleted_at.is_(None),
        )
    )
    target_section_id = section_id if section_id is not None else plan.section_id
    if target_section_id is not None:
        query = query.where(Enrollment.section_id == target_section_id)
    elif plan.grade_level_id is not None:
        query = query.where(
            Section.school_id == user.school_id,
            Section.grade_level_id == plan.grade_level_id,
        )
    enrollments = list(db.execute(query.order_by(Student.full_name, Student.id)).all())

    active_items = [
        (pi, fee_items[pi.fee_item_id])
        for pi in plan_items
        if fee_items[pi.fee_item_id].is_active
    ]
    if not active_items:
        return {"created": 0, "skipped": len(enrollments), "errors": []}

    candidate_ids = [student.id for _, student, _ in enrollments]
    existing_students: set[int] = set()
    if candidate_ids:
        existing_students = set(
            db.scalars(
                select(Invoice.student_id).where(
                    Invoice.school_id == user.school_id,
                    Invoice.academic_year_id == academic_year_id,
                    Invoice.term_id == term_id,
                    Invoice.student_id.in_(candidate_ids),
                )
            ).all()
        )

    created = 0
    skipped = 0
    errors: list[dict] = []

    for chunk_start in range(0, len(enrollments), BULK_INVOICE_CHUNK):
        chunk = enrollments[chunk_start : chunk_start + BULK_INVOICE_CHUNK]
        pending: list[tuple[Enrollment, Student, list[InvoiceLine], Decimal]] = []

        for enrollment, student, grade_level_id in chunk:
            if student.id in existing_students:
                skipped += 1
                continue
            line_error = None
            for _pi, fee_item in active_items:
                line_error = _line_error(fee_item, enrollment, grade_level_id)
                if line_error:
                    break
            if line_error:
                db.rollback()
                errors.append({"student_id": student.id, "error": line_error})
                continue
            lines = [
                InvoiceLine(
                    fee_item_id=pi.fee_item_id,
                    description=fee_item.name,
                    quantity=pi.quantity,
                    unit_price=fee_item.amount,
                )
                for pi, fee_item in active_items
            ]
            total = _money(sum((line.quantity * line.unit_price for line in lines), Decimal("0")))
            if total <= 0:
                errors.append(
                    {"student_id": student.id, "error": "إجمالي الفاتورة يجب أن يكون أكبر من صفر"}
                )
                continue
            pending.append((enrollment, student, lines, total))

        if not pending:
            continue

        try:
            # Hold the numbering lock until this chunk is committed, then re-check
            # existing invoices so a concurrent single creation cannot race us.
            acquire_numbering_lock(db, user.school_id)
            fresh_existing = set(
                db.scalars(
                    select(Invoice.student_id).where(
                        Invoice.school_id == user.school_id,
                        Invoice.academic_year_id == academic_year_id,
                        Invoice.term_id == term_id,
                        Invoice.student_id.in_([student.id for _, student, _, _ in pending]),
                    )
                ).all()
            )
            ready = []
            for enrollment, student, lines, _total in pending:
                if student.id in fresh_existing:
                    skipped += 1
                else:
                    ready.append((enrollment, student, lines, total))
            numbers = allocate_invoice_numbers(
                db,
                user.school_id,
                academic_year_id,
                term_id,
                len(ready),
                lock=False,
            )
            invoices: list[tuple[Invoice, Decimal]] = []
            for (enrollment, student, lines, total), number in zip(ready, numbers, strict=True):
                invoice = Invoice(
                    school_id=user.school_id,
                    student_id=student.id,
                    enrollment_id=enrollment.id,
                    academic_year_id=academic_year_id,
                    term_id=term_id,
                    number=number,
                    issue_date=issue_date,
                    due_date=effective_due_date,
                    status="issued",
                    lines=lines,
                )
                db.add(invoice)
                invoices.append((invoice, total))
            db.flush()
            for invoice, total in invoices:
                record_audit(
                    db,
                    school_id=user.school_id,
                    user_id=user.id,
                    action="create",
                    entity="invoice",
                    entity_id=str(invoice.id),
                    after={"number": invoice.number, "total": str(total)},
                )
            db.commit()
            created += len(invoices)
            existing_students.update(invoice.student_id for invoice, _ in invoices)
        except Exception:  # pragma: no cover - defensive fallback for a failed chunk
            db.rollback()
            for enrollment, student, lines, _total in pending:
                payload = InvoiceCreate(
                    student_id=student.id,
                    enrollment_id=enrollment.id,
                    academic_year_id=academic_year_id,
                    term_id=term_id,
                    issue_date=issue_date,
                    due_date=effective_due_date,
                    lines=[
                        InvoiceLineIn(
                            fee_item_id=line.fee_item_id,
                            description=line.description,
                            quantity=line.quantity,
                            unit_price=line.unit_price,
                        )
                        for line in lines
                    ],
                )
                try:
                    _build_invoice(db, school_id=user.school_id, user=user, payload=payload)
                    db.commit()
                    created += 1
                    existing_students.add(student.id)
                except HTTPException as exc:
                    db.rollback()
                    errors.append({"student_id": student.id, "error": exc.detail})
                except Exception as exc:  # noqa: BLE001
                    db.rollback()
                    errors.append({"student_id": student.id, "error": str(exc)})

    return {"created": created, "skipped": skipped, "errors": errors}


# ================================================================ المصروفات
EXPENSE_ACCOUNT = ("5100", "مصروفات تشغيلية")
CASH_ACCOUNT = ("1000", "صندوق البنك")


@router.post("/expenses", response_model=ExpenseOut, status_code=status.HTTP_201_CREATED)
def create_expense(
    payload: ExpenseCreate,
    user: User = Depends(accounting_manage),
    db: Session = Depends(get_db),
) -> Expense:
    """تسجيل مصروف عام مع قيد محاسبي متوازن (مدين مصروفات / دائن صندوق)."""
    if payload.expense_date > school_today(db, user.school_id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="لا يمكن تسجيل مصروف بتاريخ مستقبلي",
        )
    entry = JournalEntry(
        school_id=user.school_id,
        number=next_journal_number(db, user.school_id),
        entry_date=payload.expense_date,
        kind="expense",
        memo=f"مصروف {payload.category}: {payload.description}"[:255],
        lines=[
            JournalLine(
                account_code=EXPENSE_ACCOUNT[0],
                account_name=EXPENSE_ACCOUNT[1],
                debit=payload.amount,
                credit=Decimal("0"),
            ),
            JournalLine(
                account_code=CASH_ACCOUNT[0],
                account_name=CASH_ACCOUNT[1],
                debit=Decimal("0"),
                credit=payload.amount,
            ),
        ],
    )
    db.add(entry)
    db.flush()
    _assert_balanced(entry)

    expense = Expense(
        school_id=user.school_id,
        expense_date=payload.expense_date,
        category=payload.category,
        description=payload.description,
        amount=payload.amount,
        payment_method=payload.payment_method,
        beneficiary=payload.beneficiary,
        reference=payload.reference,
        journal_entry_id=entry.id,
        created_by=user.id,
    )
    db.add(expense)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="expense",
        entity_id=str(expense.id),
        after={
            "category": expense.category,
            "amount": str(expense.amount),
            "journal_entry_id": entry.id,
        },
    )
    db.commit()
    db.refresh(expense)
    return expense


@router.get("/expenses", response_model=List[ExpenseOut])
def list_expenses(
    response: Response,
    from_date: Optional[date] = Query(default=None),
    to_date: Optional[date] = Query(default=None),
    category: Optional[str] = Query(default=None, max_length=60),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    user: User = Depends(accounting_view),
    db: Session = Depends(get_db),
) -> List[Expense]:
    if from_date is not None and to_date is not None and to_date < from_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="تاريخ النهاية قبل تاريخ البداية",
        )
    query = select(Expense).where(Expense.school_id == user.school_id)
    if from_date is not None:
        query = query.where(Expense.expense_date >= from_date)
    if to_date is not None:
        query = query.where(Expense.expense_date <= to_date)
    if category:
        query = query.where(Expense.category == category)
    rows, total = paginate_scalars(
        db, query, page, page_size, Expense.expense_date.desc(), Expense.id.desc()
    )
    pagination_headers(response, total, page, page_size)
    return rows


# ================================================================ تقارير محاسبية
def _check_date_range(from_date: Optional[date], to_date: Optional[date]) -> None:
    if from_date is not None and to_date is not None and to_date < from_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="تاريخ النهاية قبل تاريخ البداية",
        )


@router.get("/accounting/trial-balance", response_model=TrialBalanceOut)
def trial_balance(
    from_date: Optional[date] = Query(default=None),
    to_date: Optional[date] = Query(default=None),
    user: User = Depends(accounting_view),
    db: Session = Depends(get_db),
) -> TrialBalanceOut:
    """ميزان المراجعة: إجمالي المدين والدائن والرصيد لكل حساب."""
    _check_date_range(from_date, to_date)
    query = (
        select(
            JournalLine.account_code,
            func.max(JournalLine.account_name),
            func.coalesce(func.sum(JournalLine.debit), 0),
            func.coalesce(func.sum(JournalLine.credit), 0),
        )
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(JournalEntry.school_id == user.school_id)
        .group_by(JournalLine.account_code)
        .order_by(JournalLine.account_code)
    )
    if from_date is not None:
        query = query.where(JournalEntry.entry_date >= from_date)
    if to_date is not None:
        query = query.where(JournalEntry.entry_date <= to_date)

    rows: List[TrialBalanceRow] = []
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for code, name, debit, credit in db.execute(query).all():
        debit_dec = _money(Decimal(str(debit)))
        credit_dec = _money(Decimal(str(credit)))
        total_debit += debit_dec
        total_credit += credit_dec
        rows.append(
            TrialBalanceRow(
                account_code=code,
                account_name=name or code,
                debit=debit_dec,
                credit=credit_dec,
                balance=_money(debit_dec - credit_dec),
            )
        )
    return TrialBalanceOut(
        from_date=from_date,
        to_date=to_date,
        rows=rows,
        total_debit=_money(total_debit),
        total_credit=_money(total_credit),
    )


@router.get("/accounting/ledger", response_model=LedgerOut)
def account_ledger(
    account_code: str = Query(min_length=1, max_length=30),
    from_date: Optional[date] = Query(default=None),
    to_date: Optional[date] = Query(default=None),
    user: User = Depends(accounting_view),
    db: Session = Depends(get_db),
) -> LedgerOut:
    """دفتر الأستاذ لحساب: الحركات بالترتيب مع الرصيد التراكمي."""
    _check_date_range(from_date, to_date)
    query = (
        select(JournalLine, JournalEntry)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(
            JournalEntry.school_id == user.school_id,
            JournalLine.account_code == account_code,
        )
        .order_by(JournalEntry.entry_date, JournalEntry.id, JournalLine.id)
    )
    if from_date is not None:
        query = query.where(JournalEntry.entry_date >= from_date)
    if to_date is not None:
        query = query.where(JournalEntry.entry_date <= to_date)

    rows: List[LedgerRow] = []
    running = Decimal("0")
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for line, entry in db.execute(query).all():
        debit_dec = _money(line.debit)
        credit_dec = _money(line.credit)
        running += debit_dec - credit_dec
        total_debit += debit_dec
        total_credit += credit_dec
        rows.append(
            LedgerRow(
                entry_id=entry.id,
                entry_number=entry.number,
                entry_date=entry.entry_date,
                kind=entry.kind,
                memo=entry.memo,
                debit=debit_dec,
                credit=credit_dec,
                balance=_money(running),
            )
        )
    return LedgerOut(
        account_code=account_code,
        from_date=from_date,
        to_date=to_date,
        rows=rows,
        total_debit=_money(total_debit),
        total_credit=_money(total_credit),
    )
