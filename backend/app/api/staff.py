from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.deps import require_any_permission
from app.db.session import get_db
from app.models import PayrollItem, Staff, TimetableSlot, User
from app.schemas.common import Message
from app.schemas.staff import StaffCreate, StaffOut, StaffUpdate
from app.services.audit import record_audit, snapshot

router = APIRouter(prefix="/staff", tags=["staff"])

view = require_any_permission("timetable.view", "staff.view")
manage = require_any_permission("academic.manage", "staff.manage")
STAFF_FIELDS = ["full_name", "employee_no", "job_title", "phone", "base_salary", "is_active"]


def _get_staff(db: Session, school_id: int, staff_id: int) -> Staff:
    member = db.get(Staff, staff_id)
    if member is None or member.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المعلم غير موجود")
    return member


@router.get("", response_model=List[StaffOut])
def list_staff(
    search: Optional[str] = Query(default=None),
    active_only: bool = Query(default=True),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> List[Staff]:
    query = select(Staff).where(Staff.school_id == user.school_id)
    if active_only:
        query = query.where(Staff.is_active.is_(True))
    if search:
        like = f"%{search}%"
        query = query.where(or_(Staff.full_name.ilike(like), Staff.employee_no.ilike(like)))
    return list(db.scalars(query.order_by(Staff.full_name)).all())


@router.post("", response_model=StaffOut, status_code=status.HTTP_201_CREATED)
def create_staff(
    payload: StaffCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Staff:
    member = Staff(school_id=user.school_id, **payload.model_dump())
    db.add(member)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="staff",
        entity_id=str(member.id),
        after=snapshot(member, ["full_name", "employee_no", "job_title", "phone", "base_salary"]),
    )
    db.commit()
    db.refresh(member)
    return member


@router.patch("/{staff_id}", response_model=StaffOut)
def update_staff(
    staff_id: int,
    payload: StaffUpdate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Staff:
    member = _get_staff(db, user.school_id, staff_id)
    data = payload.model_dump(exclude_unset=True)
    before = snapshot(member, STAFF_FIELDS)
    for field, value in data.items():
        setattr(member, field, value)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="staff",
        entity_id=str(member.id),
        before=before,
        after=snapshot(member, STAFF_FIELDS),
    )
    db.commit()
    db.refresh(member)
    return member


@router.delete("/{staff_id}", response_model=Message)
def delete_staff(
    staff_id: int,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Message:
    member = _get_staff(db, user.school_id, staff_id)
    slots = db.scalar(
        select(func.count()).select_from(TimetableSlot).where(TimetableSlot.staff_id == member.id)
    ) or 0
    if slots:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="لا يمكن حذف معلم مرتبط بحصص في الجدول",
        )
    payroll_items = db.scalar(
        select(func.count()).select_from(PayrollItem).where(PayrollItem.staff_id == member.id)
    ) or 0
    if payroll_items:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="لا يمكن حذف موظف له سجلات رواتب، أوقفه بدلًا من حذفه",
        )
    before = snapshot(member, ["full_name", "employee_no"])
    db.delete(member)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="staff",
        entity_id=str(member.id),
        before=before,
    )
    db.commit()
    return Message(detail="تم حذف المعلم")
