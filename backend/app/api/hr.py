from __future__ import annotations

import calendar
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import require_permissions
from app.core.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    paginate_scalars,
    pagination_headers,
)
from app.core.time import school_today
from app.db.session import get_db
from app.models import (
    JournalEntry,
    JournalLine,
    PayrollItem,
    PayrollRun,
    Staff,
    StaffAttendance,
    StaffLeave,
    User,
)
from app.schemas.common import Message
from app.schemas.hr import (
    PayrollItemOut,
    PayrollItemUpdate,
    PayrollRunCreate,
    PayrollRunOut,
    PayrollRunSummary,
    StaffAttendanceRow,
    StaffAttendanceSaveRequest,
    StaffAttendanceSaveResponse,
    StaffAttendanceSheet,
    StaffLeaveCreate,
    StaffLeaveDecision,
    StaffLeaveOut,
)
from app.services.audit import record_audit, snapshot
from app.services.numbering import next_journal_number

router = APIRouter(prefix="/hr", tags=["hr"])

staff_view = require_permissions("staff.view")
staff_manage = require_permissions("staff.manage")
payroll_view = require_permissions("payroll.view")
payroll_manage = require_permissions("payroll.manage")
payroll_approve = require_permissions("payroll.manage", "accounting.manage")

SALARY_EXPENSE = ("5000", "مصروف الرواتب")
SALARY_CASH = ("1000", "صندوق البنك")


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _get_staff(db: Session, school_id: int, staff_id: int) -> Staff:
    member = db.get(Staff, staff_id)
    if member is None or member.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الموظف غير موجود")
    return member


def _get_leave(db: Session, school_id: int, leave_id: int) -> StaffLeave:
    leave = db.get(StaffLeave, leave_id)
    if leave is None or leave.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="طلب الإجازة غير موجود")
    return leave


def _get_run(db: Session, school_id: int, run_id: int, *, lock: bool = False) -> PayrollRun:
    if lock:
        run = db.scalar(
            select(PayrollRun)
            .where(PayrollRun.id == run_id, PayrollRun.school_id == school_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    else:
        run = db.get(PayrollRun, run_id)
    if run is None or run.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="مسير الرواتب غير موجود")
    return run


# ================================================================ حضور الموظفين
@router.get("/attendance", response_model=StaffAttendanceSheet)
def get_staff_attendance(
    attendance_date: date = Query(...),
    user: User = Depends(staff_view),
    db: Session = Depends(get_db),
) -> StaffAttendanceSheet:
    """كشف حضور كل الموظفين النشطين في يوم واحد."""
    staff_rows = list(
        db.scalars(
            select(Staff)
            .where(Staff.school_id == user.school_id, Staff.is_active.is_(True))
            .order_by(Staff.full_name, Staff.id)
        ).all()
    )
    records: Dict[int, StaffAttendance] = {}
    if staff_rows:
        rows = db.scalars(
            select(StaffAttendance).where(
                StaffAttendance.school_id == user.school_id,
                StaffAttendance.attendance_date == attendance_date,
                StaffAttendance.staff_id.in_([member.id for member in staff_rows]),
            )
        ).all()
        records = {row.staff_id: row for row in rows}
    return StaffAttendanceSheet(
        attendance_date=attendance_date,
        items=[
            StaffAttendanceRow(
                staff_id=member.id,
                employee_no=member.employee_no,
                full_name=member.full_name,
                job_title=member.job_title,
                status=records[member.id].status if member.id in records else None,  # type: ignore[arg-type]
                notes=records[member.id].notes if member.id in records else None,
            )
            for member in staff_rows
        ],
    )


@router.put("/attendance", response_model=StaffAttendanceSaveResponse)
def save_staff_attendance(
    payload: StaffAttendanceSaveRequest,
    user: User = Depends(staff_manage),
    db: Session = Depends(get_db),
) -> StaffAttendanceSaveResponse:
    """حفظ حضور الموظفين بطلب واحد: إدراج الجديد وتحديث الموجود."""
    today = school_today(db, user.school_id)
    if payload.attendance_date > today:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="لا يمكن تسجيل حضور بتاريخ مستقبلي",
        )

    staff_ids = [entry.staff_id for entry in payload.records]
    if len(set(staff_ids)) != len(staff_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="موظف مكرر في الطلب"
        )
    if staff_ids:
        valid_ids = set(
            db.scalars(
                select(Staff.id).where(
                    Staff.school_id == user.school_id, Staff.id.in_(staff_ids)
                )
            ).all()
        )
        unknown = set(staff_ids) - valid_ids
        if unknown:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="موظف غير موجود في المدرسة",
            )

    existing: Dict[int, StaffAttendance] = {}
    if staff_ids:
        rows = db.scalars(
            select(StaffAttendance).where(
                StaffAttendance.school_id == user.school_id,
                StaffAttendance.attendance_date == payload.attendance_date,
                StaffAttendance.staff_id.in_(staff_ids),
            )
        ).all()
        existing = {row.staff_id: row for row in rows}

    for entry in payload.records:
        record = existing.get(entry.staff_id)
        if record is not None:
            record.status = entry.status
            record.notes = entry.notes
            record.recorded_by = user.id
        else:
            db.add(
                StaffAttendance(
                    school_id=user.school_id,
                    staff_id=entry.staff_id,
                    attendance_date=payload.attendance_date,
                    status=entry.status,
                    notes=entry.notes,
                    recorded_by=user.id,
                )
            )

    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="mark_staff_attendance",
        entity="staff_attendance",
        entity_id=payload.attendance_date.isoformat(),
        after={"saved": len(payload.records), "date": payload.attendance_date.isoformat()},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="تعذر حفظ الحضور، أعد المحاولة"
        ) from exc
    return StaffAttendanceSaveResponse(
        saved=len(payload.records), attendance_date=payload.attendance_date
    )


# ================================================================ الإجازات
def _leave_out(leave: StaffLeave, staff_name: Optional[str]) -> StaffLeaveOut:
    return StaffLeaveOut(
        id=leave.id,
        staff_id=leave.staff_id,
        staff_name=staff_name,
        leave_type=leave.leave_type,
        start_date=leave.start_date,
        end_date=leave.end_date,
        reason=leave.reason,
        status=leave.status,
        decided_by=leave.decided_by,
        decided_at=leave.decided_at,
        decision_note=leave.decision_note,
        created_at=leave.created_at,
    )


@router.get("/leaves", response_model=List[StaffLeaveOut])
def list_leaves(
    status_: Optional[str] = Query(default=None, alias="status"),
    staff_id: Optional[int] = Query(default=None),
    user: User = Depends(staff_view),
    db: Session = Depends(get_db),
) -> List[StaffLeaveOut]:
    query = (
        select(StaffLeave, Staff.full_name)
        .join(Staff, Staff.id == StaffLeave.staff_id)
        .where(StaffLeave.school_id == user.school_id)
    )
    if status_ is not None:
        query = query.where(StaffLeave.status == status_)
    if staff_id is not None:
        query = query.where(StaffLeave.staff_id == staff_id)
    rows = db.execute(query.order_by(StaffLeave.id.desc())).all()
    return [_leave_out(leave, name) for leave, name in rows]


@router.post("/leaves", response_model=StaffLeaveOut, status_code=status.HTTP_201_CREATED)
def create_leave(
    payload: StaffLeaveCreate,
    user: User = Depends(staff_manage),
    db: Session = Depends(get_db),
) -> StaffLeaveOut:
    member = _get_staff(db, user.school_id, payload.staff_id)
    overlap = db.scalar(
        select(StaffLeave.id).where(
            StaffLeave.school_id == user.school_id,
            StaffLeave.staff_id == member.id,
            StaffLeave.status.in_(["pending", "approved"]),
            StaffLeave.start_date <= payload.end_date,
            StaffLeave.end_date >= payload.start_date,
        )
    )
    if overlap:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="توجد إجازة أخرى للموظف في نفس الفترة",
        )
    leave = StaffLeave(
        school_id=user.school_id,
        staff_id=member.id,
        leave_type=payload.leave_type,
        start_date=payload.start_date,
        end_date=payload.end_date,
        reason=payload.reason,
        status="pending",
    )
    db.add(leave)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="staff_leave",
        entity_id=str(leave.id),
        after={
            "staff_id": member.id,
            "start_date": payload.start_date.isoformat(),
            "end_date": payload.end_date.isoformat(),
            "leave_type": payload.leave_type,
        },
    )
    db.commit()
    db.refresh(leave)
    return _leave_out(leave, member.full_name)


@router.patch("/leaves/{leave_id}", response_model=StaffLeaveOut)
def decide_leave(
    leave_id: int,
    payload: StaffLeaveDecision,
    user: User = Depends(staff_manage),
    db: Session = Depends(get_db),
) -> StaffLeaveOut:
    leave = _get_leave(db, user.school_id, leave_id)
    if leave.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="تم البت في طلب الإجازة مسبقًا"
        )
    leave.status = payload.status
    leave.decision_note = payload.decision_note
    leave.decided_by = user.id
    leave.decided_at = datetime.now(timezone.utc)
    member = db.get(Staff, leave.staff_id)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="decide",
        entity="staff_leave",
        entity_id=str(leave.id),
        before={"status": "pending"},
        after={"status": leave.status},
    )
    db.commit()
    db.refresh(leave)
    return _leave_out(leave, member.full_name if member else None)


# ================================================================ الرواتب
def _payroll_item_out(item: PayrollItem, member: Optional[Staff]) -> PayrollItemOut:
    return PayrollItemOut(
        id=item.id,
        staff_id=item.staff_id,
        staff_name=member.full_name if member else None,
        employee_no=member.employee_no if member else None,
        base_salary=item.base_salary,
        bonuses=item.bonuses,
        deductions=item.deductions,
        net=item.net,
        notes=item.notes,
    )


def _run_out(db: Session, run: PayrollRun) -> PayrollRunOut:
    rows = db.execute(
        select(PayrollItem, Staff)
        .join(Staff, Staff.id == PayrollItem.staff_id)
        .where(PayrollItem.run_id == run.id)
        .order_by(Staff.full_name, Staff.id)
    ).all()
    return PayrollRunOut(
        id=run.id,
        month=run.month,
        status=run.status,
        total_net=run.total_net,
        items_count=len(rows),
        journal_entry_id=run.journal_entry_id,
        approved_at=run.approved_at,
        created_at=run.created_at,
        items=[_payroll_item_out(item, member) for item, member in rows],
    )


@router.get("/payroll-runs", response_model=List[PayrollRunSummary])
def list_payroll_runs(
    response: Response,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    user: User = Depends(payroll_view),
    db: Session = Depends(get_db),
) -> List[PayrollRunSummary]:
    query = select(PayrollRun).where(PayrollRun.school_id == user.school_id)
    runs, total = paginate_scalars(
        db, query, page, page_size, PayrollRun.month.desc(), PayrollRun.id.desc()
    )
    pagination_headers(response, total, page, page_size)
    counts: dict[int, int] = {}
    if runs:
        counts = dict(
            db.execute(
                select(PayrollItem.run_id, func.count())
                .where(PayrollItem.run_id.in_([run.id for run in runs]))
                .group_by(PayrollItem.run_id)
            ).all()
        )
    return [
        PayrollRunSummary(
            id=run.id,
            month=run.month,
            status=run.status,
            total_net=run.total_net,
            items_count=int(counts.get(run.id, 0)),
            journal_entry_id=run.journal_entry_id,
            approved_at=run.approved_at,
            created_at=run.created_at,
        )
        for run in runs
    ]


@router.get("/payroll-runs/{run_id}", response_model=PayrollRunOut)
def get_payroll_run(
    run_id: int, user: User = Depends(payroll_view), db: Session = Depends(get_db)
) -> PayrollRunOut:
    run = _get_run(db, user.school_id, run_id)
    return _run_out(db, run)


@router.post("/payroll-runs", response_model=PayrollRunOut, status_code=status.HTTP_201_CREATED)
def create_payroll_run(
    payload: PayrollRunCreate,
    user: User = Depends(payroll_manage),
    db: Session = Depends(get_db),
) -> PayrollRunOut:
    """ينشئ مسير رواتب شهريًا (مسودة) لكل الموظفين النشطين بأساس رواتبهم."""
    duplicate = db.scalar(
        select(PayrollRun.id).where(
            PayrollRun.school_id == user.school_id, PayrollRun.month == payload.month
        )
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="يوجد مسير رواتب لهذا الشهر بالفعل"
        )

    staff_rows = list(
        db.scalars(
            select(Staff)
            .where(Staff.school_id == user.school_id, Staff.is_active.is_(True))
            .order_by(Staff.id)
        ).all()
    )
    if not staff_rows:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="لا يوجد موظفون نشطون لإعداد مسير الرواتب",
        )

    absent_counts: Dict[int, int] = {}
    if payload.apply_attendance:
        year_num, month_num = (int(part) for part in payload.month.split("-"))
        month_start = date(year_num, month_num, 1)
        month_end = date(year_num, month_num, calendar.monthrange(year_num, month_num)[1])
        active_ids = [member.id for member in staff_rows]
        absent_counts = dict(
            db.execute(
                select(StaffAttendance.staff_id, func.count())
                .where(
                    StaffAttendance.school_id == user.school_id,
                    StaffAttendance.status == "absent",
                    StaffAttendance.attendance_date >= month_start,
                    StaffAttendance.attendance_date <= month_end,
                    StaffAttendance.staff_id.in_(active_ids),
                )
                .group_by(StaffAttendance.staff_id)
            ).all()
        )

    run = PayrollRun(school_id=user.school_id, month=payload.month, status="draft")
    db.add(run)
    db.flush()
    total = Decimal("0")
    for member in staff_rows:
        base = _money(member.base_salary or Decimal("0"))
        absent_days = int(absent_counts.get(member.id, 0))
        deductions = Decimal("0")
        notes: Optional[str] = None
        if absent_days > 0:
            # خصم يوم الأجر = الراتب الأساسي / 30، مع عدم تجاوزه للراتب الأساسي.
            deductions = min(_money(base * Decimal(absent_days) / Decimal("30")), base)
            notes = f"خصم غياب {absent_days} يوم"
        net = _money(base - deductions)
        db.add(
            PayrollItem(
                run_id=run.id,
                staff_id=member.id,
                base_salary=base,
                bonuses=Decimal("0"),
                deductions=deductions,
                net=net,
                notes=notes,
            )
        )
        total += net
    run.total_net = _money(total)

    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="payroll_run",
        entity_id=str(run.id),
        after={"month": run.month, "items": len(staff_rows), "total_net": str(run.total_net)},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="يوجد مسير رواتب لهذا الشهر بالفعل"
        ) from exc
    db.refresh(run)
    return _run_out(db, run)


@router.patch("/payroll-runs/{run_id}/items/{item_id}", response_model=PayrollItemOut)
def update_payroll_item(
    run_id: int,
    item_id: int,
    payload: PayrollItemUpdate,
    user: User = Depends(payroll_manage),
    db: Session = Depends(get_db),
) -> PayrollItemOut:
    run = _get_run(db, user.school_id, run_id, lock=True)
    if run.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="لا يمكن تعديل مسير رواتب معتمد"
        )
    item = db.get(PayrollItem, item_id)
    if item is None or item.run_id != run.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="سطر الراتب غير موجود")

    data = payload.model_dump(exclude_unset=True)
    base = data.get("base_salary", item.base_salary)
    bonuses = data.get("bonuses", item.bonuses)
    deductions = data.get("deductions", item.deductions)
    if base is None:
        base = item.base_salary or Decimal("0")
    if bonuses is None:
        bonuses = item.bonuses or Decimal("0")
    if deductions is None:
        deductions = item.deductions or Decimal("0")
    if deductions > base + bonuses:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="الخصومات لا يمكن أن تتجاوز الراتب الأساسي مع المكافآت",
        )
    item.base_salary = _money(base)
    item.bonuses = _money(bonuses)
    item.deductions = _money(deductions)
    item.net = _money(base + bonuses - deductions)
    if "notes" in data:
        item.notes = data["notes"]

    db.flush()
    total = db.scalar(
        select(func.coalesce(func.sum(PayrollItem.net), 0)).where(PayrollItem.run_id == run.id)
    ) or Decimal("0")
    run.total_net = _money(Decimal(str(total)))
    member = db.get(Staff, item.staff_id)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="payroll_item",
        entity_id=str(item.id),
        after={"net": str(item.net), "run_id": run.id},
    )
    db.commit()
    db.refresh(item)
    db.refresh(run)
    return _payroll_item_out(item, member)


@router.post("/payroll-runs/{run_id}/approve", response_model=PayrollRunOut)
def approve_payroll_run(
    run_id: int,
    user: User = Depends(payroll_approve),
    db: Session = Depends(get_db),
) -> PayrollRunOut:
    """يعتمد المسير وينشئ قيدًا محاسبيًا متوازنًا: مصروف رواتب / صندوق."""
    run = _get_run(db, user.school_id, run_id, lock=True)
    if run.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="المسير معتمد بالفعل"
        )
    total = _money(run.total_net)
    if total <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="إجمالي صافي الرواتب يجب أن يكون أكبر من صفر",
        )

    entry = JournalEntry(
        school_id=user.school_id,
        number=next_journal_number(db, user.school_id),
        entry_date=school_today(db, user.school_id),
        kind="payroll",
        memo=f"رواتب {run.month}",
        lines=[
            JournalLine(
                account_code=SALARY_EXPENSE[0],
                account_name=SALARY_EXPENSE[1],
                debit=total,
                credit=Decimal("0"),
            ),
            JournalLine(
                account_code=SALARY_CASH[0],
                account_name=SALARY_CASH[1],
                debit=Decimal("0"),
                credit=total,
            ),
        ],
    )
    db.add(entry)
    db.flush()

    run.status = "approved"
    run.journal_entry_id = entry.id
    run.approved_by = user.id
    run.approved_at = datetime.now(timezone.utc)

    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="approve",
        entity="payroll_run",
        entity_id=str(run.id),
        after={"month": run.month, "total_net": str(total), "journal_entry_id": entry.id},
    )
    db.commit()
    db.refresh(run)
    return _run_out(db, run)


@router.delete("/payroll-runs/{run_id}", response_model=Message)
def delete_payroll_run(
    run_id: int,
    user: User = Depends(payroll_manage),
    db: Session = Depends(get_db),
) -> Message:
    run = _get_run(db, user.school_id, run_id, lock=True)
    if run.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="لا يمكن حذف مسير رواتب معتمد"
        )
    before = snapshot(run, ["month", "status", "total_net"])
    db.delete(run)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="payroll_run",
        entity_id=str(run_id),
        before=before,
    )
    db.commit()
    return Message(detail="تم حذف مسير الرواتب")
