from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import require_permissions
from app.db.session import get_db
from app.models import AttendanceRecord, Enrollment, Section, Student, User
from app.schemas.attendance import (
    AttendanceSaveRequest,
    AttendanceSaveResponse,
    AttendanceSheet,
    AttendanceSheetRow,
    AttendanceSummaryRow,
)
from app.services.audit import record_audit
from app.services.notifications import notify_guardians, student_names

router = APIRouter(prefix="/attendance", tags=["attendance"])

view = require_permissions("attendance.view")
manage = require_permissions("attendance.manage")


def _get_section(db: Session, school_id: int, section_id: int) -> Section:
    section = db.get(Section, section_id)
    if section is None or section.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="القسم غير موجود")
    return section


def _section_students(db: Session, school_id: int, section_id: int):
    """الطلاب النشطون المسجلون في القسم."""
    rows = db.execute(
        select(Enrollment, Student)
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Enrollment.school_id == school_id,
            Enrollment.section_id == section_id,
            Enrollment.status == "active",
            Student.deleted_at.is_(None),
        )
        .order_by(Student.full_name, Student.id)
    ).all()
    return rows


@router.get("", response_model=AttendanceSheet)
def get_sheet(
    section_id: int = Query(...),
    attendance_date: date = Query(...),
    period_no: int = Query(default=0, ge=0, le=20),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> AttendanceSheet:
    """كشف حضور القسم: كل الطلاب المسجلين مع حالة كل طالب إن وُجدت."""
    section = _get_section(db, user.school_id, section_id)
    enrolled = _section_students(db, user.school_id, section.id)
    student_ids = [student.id for _, student in enrolled]

    records: Dict[int, AttendanceRecord] = {}
    if student_ids:
        rows = db.scalars(
            select(AttendanceRecord).where(
                AttendanceRecord.school_id == user.school_id,
                AttendanceRecord.attendance_date == attendance_date,
                AttendanceRecord.period_no == period_no,
                AttendanceRecord.student_id.in_(student_ids),
            )
        ).all()
        records = {record.student_id: record for record in rows}

    items = [
        AttendanceSheetRow(
            student_id=student.id,
            student_no=student.student_no,
            full_name=student.full_name,
            roll_no=enrollment.roll_no,
            status=records[student.id].status if student.id in records else None,
            reason=records[student.id].reason if student.id in records else None,
        )
        for enrollment, student in enrolled
    ]
    return AttendanceSheet(
        section_id=section.id,
        attendance_date=attendance_date,
        period_no=period_no,
        items=items,
    )


@router.put("", response_model=AttendanceSaveResponse)
def save_sheet(
    payload: AttendanceSaveRequest,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> AttendanceSaveResponse:
    """حفظ حضور القسم بطلب واحد: إدراج الجديد وتحديث الموجود."""
    section = _get_section(db, user.school_id, payload.section_id)

    today = datetime.now(timezone.utc).date()
    if payload.attendance_date > today:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="لا يمكن تسجيل حضور بتاريخ مستقبلي",
        )

    enrolled = _section_students(db, user.school_id, section.id)
    eligible_ids = {student.id for _, student in enrolled}
    for entry in payload.records:
        if entry.student_id not in eligible_ids:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"الطالب {entry.student_id} غير مسجل في هذا القسم",
            )

    student_ids = [entry.student_id for entry in payload.records]
    existing: Dict[int, AttendanceRecord] = {}
    if student_ids:
        rows = db.scalars(
            select(AttendanceRecord).where(
                AttendanceRecord.school_id == user.school_id,
                AttendanceRecord.attendance_date == payload.attendance_date,
                AttendanceRecord.period_no == payload.period_no,
                AttendanceRecord.student_id.in_(student_ids),
            )
        ).all()
        existing = {record.student_id: record for record in rows}

    for entry in payload.records:
        record = existing.get(entry.student_id)
        if record is not None:
            record.status = entry.status
            record.reason = entry.reason
            record.recorded_by = user.id
            record.section_id = section.id
        else:
            db.add(
                AttendanceRecord(
                    school_id=user.school_id,
                    academic_year_id=section.academic_year_id,
                    section_id=section.id,
                    student_id=entry.student_id,
                    attendance_date=payload.attendance_date,
                    period_no=payload.period_no,
                    status=entry.status,
                    reason=entry.reason,
                    recorded_by=user.id,
                )
            )

    # إشعار أولياء أمور الطلاب الغائبين الذين لديهم حساب بوابة
    absent_ids = [
        entry.student_id for entry in payload.records if entry.status == "absent"
    ]
    if absent_ids:
        names = student_names(db, user.school_id, absent_ids)
        for student_id in absent_ids:
            notify_guardians(
                db,
                school_id=user.school_id,
                student_id=student_id,
                title=f"غياب الطالب {names.get(student_id, '')}".strip(),
                body=f"تم تسجيل غياب الطالب بتاريخ {payload.attendance_date.isoformat()}",
                category="attendance",
                entity_type="student",
                entity_id=str(student_id),
            )

    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="mark_attendance",
        entity="section",
        entity_id=str(section.id),
        after={
            "attendance_date": payload.attendance_date.isoformat(),
            "period_no": payload.period_no,
            "saved": len(payload.records),
        },
    )
    db.commit()
    return AttendanceSaveResponse(
        saved=len(payload.records),
        section_id=section.id,
        attendance_date=payload.attendance_date,
        period_no=payload.period_no,
    )


@router.get("/summary", response_model=List[AttendanceSummaryRow])
def attendance_summary(
    section_id: int = Query(...),
    from_date: date = Query(...),
    to_date: date = Query(...),
    period_no: Optional[int] = Query(default=None, ge=0, le=20),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> List[AttendanceSummaryRow]:
    """ملخص حضور طلاب القسم بين تاريخين: عدّاد لكل حالة."""
    section = _get_section(db, user.school_id, section_id)
    if to_date < from_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="تاريخ النهاية قبل تاريخ البداية",
        )

    enrolled = _section_students(db, user.school_id, section.id)

    query = (
        select(
            AttendanceRecord.student_id,
            AttendanceRecord.status,
            func.count().label("total"),
        )
        .where(
            AttendanceRecord.school_id == user.school_id,
            AttendanceRecord.section_id == section.id,
            AttendanceRecord.attendance_date >= from_date,
            AttendanceRecord.attendance_date <= to_date,
        )
        .group_by(AttendanceRecord.student_id, AttendanceRecord.status)
    )
    if period_no is not None:
        query = query.where(AttendanceRecord.period_no == period_no)

    counts: Dict[int, Dict[str, int]] = {}
    for student_id, record_status, total in db.execute(query).all():
        counts.setdefault(student_id, {})[record_status] = int(total)

    result: List[AttendanceSummaryRow] = []
    for _, student in enrolled:
        student_counts = counts.get(student.id, {})
        result.append(
            AttendanceSummaryRow(
                student_id=student.id,
                student_no=student.student_no,
                full_name=student.full_name,
                present=student_counts.get("present", 0),
                absent=student_counts.get("absent", 0),
                late=student_counts.get("late", 0),
                excused=student_counts.get("excused", 0),
                total=sum(student_counts.values()),
            )
        )
    return result
