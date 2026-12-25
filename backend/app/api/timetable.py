from __future__ import annotations

from typing import Dict, List, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import require_permissions
from app.db.session import get_db
from app.models import Period, Section, Staff, Subject, TimetableSlot, User
from app.schemas.common import Message
from app.schemas.timetable import (
    PeriodCreate,
    PeriodOut,
    TimetableSaveRequest,
    TimetableSlotOut,
)
from app.services.audit import record_audit

router = APIRouter(tags=["timetable"])

view = require_permissions("timetable.view")
manage = require_permissions("timetable.manage")

DAY_NAMES = ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"]


def _get_section(db: Session, school_id: int, section_id: int) -> Section:
    section = db.get(Section, section_id)
    if section is None or section.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="القسم غير موجود")
    return section


# ================================================================ الحصص الدراسية
@router.get("/periods", response_model=List[PeriodOut])
def list_periods(
    user: User = Depends(view), db: Session = Depends(get_db)
) -> List[Period]:
    return list(
        db.scalars(
            select(Period).where(Period.school_id == user.school_id).order_by(Period.seq)
        ).all()
    )


@router.post("/periods", response_model=PeriodOut, status_code=status.HTTP_201_CREATED)
def create_period(
    payload: PeriodCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Period:
    duplicate = db.scalar(
        select(Period.id).where(
            Period.school_id == user.school_id, Period.seq == payload.seq
        )
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="رقم الحصة مستخدم بالفعل"
        )
    if payload.start_time and payload.end_time and payload.end_time <= payload.start_time:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="وقت النهاية يجب أن يكون بعد وقت البداية",
        )

    period = Period(school_id=user.school_id, **payload.model_dump())
    db.add(period)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="period",
        entity_id=str(period.id),
        after={"seq": period.seq, "name": period.name},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="رقم الحصة مستخدم بالفعل"
        ) from exc
    db.refresh(period)
    return period


@router.delete("/periods/{period_id}", response_model=Message)
def delete_period(
    period_id: int,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Message:
    period = db.get(Period, period_id)
    if period is None or period.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الحصة غير موجودة")
    db.delete(period)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="period",
        entity_id=str(period.id),
        before={"seq": period.seq, "name": period.name},
    )
    db.commit()
    return Message(detail="تم حذف الحصة")


# ================================================================ الجدول الأسبوعي
@router.get("/timetable", response_model=List[TimetableSlotOut])
def get_timetable(
    section_id: int = Query(...),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> List[TimetableSlot]:
    section = _get_section(db, user.school_id, section_id)
    return list(
        db.scalars(
            select(TimetableSlot)
            .where(
                TimetableSlot.school_id == user.school_id,
                TimetableSlot.section_id == section.id,
            )
            .order_by(TimetableSlot.day_of_week, TimetableSlot.period_no)
        ).all()
    )


@router.put("/timetable", response_model=List[TimetableSlotOut])
def save_timetable(
    payload: TimetableSaveRequest,
    section_id: int = Query(...),
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> List[TimetableSlot]:
    """يستبدل جدول قسم كاملًا بعد التحقق من المواد والمعلمين والتعارضات."""
    section = _get_section(db, user.school_id, section_id)

    # 1) تكرار اليوم/الحصة داخل الطلب نفسه
    seen: Dict[Tuple[int, int], int] = {}
    for index, slot in enumerate(payload.slots):
        key = (slot.day_of_week, slot.period_no)
        if key in seen:
            day_name = DAY_NAMES[slot.day_of_week]
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"تكرار حصتين في نفس الوقت: {day_name} — الحصة {slot.period_no}",
            )
        seen[key] = index

    # 2) التحقق من المواد والمعلمين
    subject_ids = {slot.subject_id for slot in payload.slots}
    staff_ids = {slot.staff_id for slot in payload.slots if slot.staff_id is not None}
    if subject_ids:
        found = set(
            db.scalars(
                select(Subject.id).where(
                    Subject.school_id == user.school_id, Subject.id.in_(subject_ids)
                )
            ).all()
        )
        missing = subject_ids - found
        if missing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="مادة غير موجودة في هذه المدرسة",
            )
    if staff_ids:
        found = set(
            db.scalars(
                select(Staff.id).where(
                    Staff.school_id == user.school_id, Staff.id.in_(staff_ids)
                )
            ).all()
        )
        missing = staff_ids - found
        if missing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="معلم غير موجود في هذه المدرسة",
            )

    # 3) تعارض المعلم: حصة أخرى لنفس المعلم في نفس اليوم والحصة بقسم آخر
    for slot in payload.slots:
        if slot.staff_id is None:
            continue
        conflict = db.execute(
            select(TimetableSlot, Section)
            .join(Section, Section.id == TimetableSlot.section_id)
            .where(
                TimetableSlot.school_id == user.school_id,
                TimetableSlot.academic_year_id == section.academic_year_id,
                TimetableSlot.staff_id == slot.staff_id,
                TimetableSlot.day_of_week == slot.day_of_week,
                TimetableSlot.period_no == slot.period_no,
                TimetableSlot.section_id != section.id,
            )
        ).first()
        if conflict is not None:
            _, other_section = conflict
            day_name = DAY_NAMES[slot.day_of_week]
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"المعلم مشغول في حصة أخرى: {day_name} — الحصة {slot.period_no} "
                    f"مع قسم {other_section.name}"
                ),
            )

    # 4) الاستبدال داخل معاملة واحدة
    db.execute(delete(TimetableSlot).where(TimetableSlot.section_id == section.id))
    new_slots = [
        TimetableSlot(
            school_id=user.school_id,
            academic_year_id=section.academic_year_id,
            section_id=section.id,
            day_of_week=slot.day_of_week,
            period_no=slot.period_no,
            subject_id=slot.subject_id,
            staff_id=slot.staff_id,
        )
        for slot in payload.slots
    ]
    db.add_all(new_slots)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="save_timetable",
        entity="section",
        entity_id=str(section.id),
        after={"slots": len(new_slots)},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="تعارض في الجدول، أعد المحاولة"
        ) from exc

    return list(
        db.scalars(
            select(TimetableSlot)
            .where(
                TimetableSlot.school_id == user.school_id,
                TimetableSlot.section_id == section.id,
            )
            .order_by(TimetableSlot.day_of_week, TimetableSlot.period_no)
        ).all()
    )
