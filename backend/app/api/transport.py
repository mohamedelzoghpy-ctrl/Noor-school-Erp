from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import require_permissions
from app.core.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    paginate,
    pagination_headers,
)
from app.db.session import get_db
from app.models import (
    AcademicYear,
    Bus,
    BusRoute,
    Enrollment,
    RouteStop,
    Student,
    StudentTransport,
    User,
)
from app.schemas.common import Message
from app.schemas.transport import (
    BusCreate,
    BusOut,
    BusUpdate,
    RouteCreate,
    RouteOut,
    RouteStopCreate,
    RouteStopOut,
    RouteUpdate,
    TransportAssignmentCreate,
    TransportAssignmentOut,
)
from app.services.audit import record_audit, snapshot

router = APIRouter(prefix="/transport", tags=["transport"])

view = require_permissions("transport.view")
manage = require_permissions("transport.manage")


def _get_bus(db: Session, school_id: int, bus_id: int) -> Bus:
    bus = db.get(Bus, bus_id)
    if bus is None or bus.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الحافلة غير موجودة")
    return bus


def _get_route(db: Session, school_id: int, route_id: int) -> BusRoute:
    route = db.get(BusRoute, route_id)
    if route is None or route.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="خط النقل غير موجود")
    return route


def _route_out(db: Session, route: BusRoute) -> RouteOut:
    bus = db.get(Bus, route.bus_id) if route.bus_id else None
    return RouteOut(
        id=route.id,
        name=route.name,
        bus_id=route.bus_id,
        bus_name=bus.name if bus else None,
        fee_amount=route.fee_amount,
        is_active=route.is_active,
        stops=[RouteStopOut.model_validate(stop) for stop in route.stops],
    )


# ================================================================ الحافلات
@router.get("/buses", response_model=List[BusOut])
def list_buses(
    active_only: bool = Query(default=False),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> List[Bus]:
    query = select(Bus).where(Bus.school_id == user.school_id)
    if active_only:
        query = query.where(Bus.is_active.is_(True))
    return list(db.scalars(query.order_by(Bus.name, Bus.id)).all())


@router.post("/buses", response_model=BusOut, status_code=status.HTTP_201_CREATED)
def create_bus(
    payload: BusCreate, user: User = Depends(manage), db: Session = Depends(get_db)
) -> Bus:
    bus = Bus(school_id=user.school_id, **payload.model_dump())
    db.add(bus)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="bus",
        entity_id=str(bus.id),
        after=snapshot(bus, ["name", "plate_no", "capacity"]),
    )
    db.commit()
    db.refresh(bus)
    return bus


@router.patch("/buses/{bus_id}", response_model=BusOut)
def update_bus(
    bus_id: int,
    payload: BusUpdate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Bus:
    bus = _get_bus(db, user.school_id, bus_id)
    before = snapshot(bus, ["name", "plate_no", "capacity", "is_active"])
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(bus, field, value)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="bus",
        entity_id=str(bus.id),
        before=before,
        after=snapshot(bus, ["name", "plate_no", "capacity", "is_active"]),
    )
    db.commit()
    db.refresh(bus)
    return bus


@router.delete("/buses/{bus_id}", response_model=Message)
def delete_bus(
    bus_id: int, user: User = Depends(manage), db: Session = Depends(get_db)
) -> Message:
    bus = _get_bus(db, user.school_id, bus_id)
    linked = db.scalar(select(BusRoute.id).where(BusRoute.bus_id == bus.id).limit(1))
    if linked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="لا يمكن حذف حافلة مرتبطة بخطوط نقل، أوقفها بدلًا من حذفها",
        )
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="bus",
        entity_id=str(bus.id),
        before=snapshot(bus, ["name", "plate_no"]),
    )
    db.delete(bus)
    db.commit()
    return Message(detail="تم حذف الحافلة")


# ================================================================ الخطوط والمحطات
@router.get("/routes", response_model=List[RouteOut])
def list_routes(
    active_only: bool = Query(default=False),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> List[RouteOut]:
    query = select(BusRoute).where(BusRoute.school_id == user.school_id)
    if active_only:
        query = query.where(BusRoute.is_active.is_(True))
    routes = list(db.scalars(query.order_by(BusRoute.name, BusRoute.id)).all())
    return [_route_out(db, route) for route in routes]


@router.post("/routes", response_model=RouteOut, status_code=status.HTTP_201_CREATED)
def create_route(
    payload: RouteCreate, user: User = Depends(manage), db: Session = Depends(get_db)
) -> RouteOut:
    if payload.bus_id is not None:
        _get_bus(db, user.school_id, payload.bus_id)
    route = BusRoute(
        school_id=user.school_id,
        name=payload.name,
        bus_id=payload.bus_id,
        fee_amount=payload.fee_amount,
    )
    db.add(route)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="bus_route",
        entity_id=str(route.id),
        after={"name": route.name, "bus_id": route.bus_id, "fee_amount": str(route.fee_amount)},
    )
    db.commit()
    return _route_out(db, route)


@router.patch("/routes/{route_id}", response_model=RouteOut)
def update_route(
    route_id: int,
    payload: RouteUpdate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> RouteOut:
    route = _get_route(db, user.school_id, route_id)
    data = payload.model_dump(exclude_unset=True)
    if data.get("bus_id") is not None:
        _get_bus(db, user.school_id, data["bus_id"])
    before = snapshot(route, ["name", "bus_id", "fee_amount", "is_active"])
    for field, value in data.items():
        setattr(route, field, value)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="bus_route",
        entity_id=str(route.id),
        before=before,
        after=snapshot(route, ["name", "bus_id", "fee_amount", "is_active"]),
    )
    db.commit()
    return _route_out(db, route)


@router.delete("/routes/{route_id}", response_model=Message)
def delete_route(
    route_id: int, user: User = Depends(manage), db: Session = Depends(get_db)
) -> Message:
    route = _get_route(db, user.school_id, route_id)
    assigned = db.scalar(
        select(StudentTransport.id).where(StudentTransport.route_id == route.id).limit(1)
    )
    if assigned:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="لا يمكن حذف خط نقل مسجل عليه طلاب",
        )
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="bus_route",
        entity_id=str(route.id),
        before={"name": route.name},
    )
    db.delete(route)
    db.commit()
    return Message(detail="تم حذف خط النقل")


@router.post(
    "/routes/{route_id}/stops", response_model=RouteStopOut, status_code=status.HTTP_201_CREATED
)
def create_stop(
    route_id: int,
    payload: RouteStopCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> RouteStop:
    route = _get_route(db, user.school_id, route_id)
    stop = RouteStop(
        route_id=route.id, name=payload.name, seq=payload.seq, pickup_time=payload.pickup_time
    )
    db.add(stop)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="route_stop",
        entity_id=str(stop.id),
        after={"route_id": route.id, "name": stop.name, "seq": stop.seq},
    )
    db.commit()
    db.refresh(stop)
    return stop


@router.delete("/stops/{stop_id}", response_model=Message)
def delete_stop(
    stop_id: int, user: User = Depends(manage), db: Session = Depends(get_db)
) -> Message:
    stop = db.get(RouteStop, stop_id)
    if stop is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المحطة غير موجودة")
    route = db.get(BusRoute, stop.route_id)
    if route is None or route.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المحطة غير موجودة")
    assigned = db.scalar(
        select(StudentTransport.id).where(StudentTransport.stop_id == stop.id).limit(1)
    )
    if assigned:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="لا يمكن حذف محطة مسجل عليها طلاب",
        )
    before = {"route_id": stop.route_id, "name": stop.name}
    db.delete(stop)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="delete",
        entity="route_stop",
        entity_id=str(stop_id),
        before=before,
    )
    db.commit()
    return Message(detail="تم حذف المحطة")


# ================================================================ تسجيل الطلاب في النقل
@router.get("/assignments", response_model=List[TransportAssignmentOut])
def list_assignments(
    response: Response,
    academic_year_id: Optional[int] = Query(default=None),
    route_id: Optional[int] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> List[TransportAssignmentOut]:
    query = (
        select(StudentTransport, Student, BusRoute, RouteStop)
        .join(Student, Student.id == StudentTransport.student_id)
        .join(BusRoute, BusRoute.id == StudentTransport.route_id)
        .outerjoin(RouteStop, RouteStop.id == StudentTransport.stop_id)
        .where(StudentTransport.school_id == user.school_id)
    )
    if academic_year_id is not None:
        query = query.where(StudentTransport.academic_year_id == academic_year_id)
    if route_id is not None:
        query = query.where(StudentTransport.route_id == route_id)
    rows, total = paginate(
        db, query, page, page_size, BusRoute.name, Student.full_name, Student.id
    )
    pagination_headers(response, total, page, page_size)
    return [
        TransportAssignmentOut(
            id=link.id,
            student_id=student.id,
            student_no=student.student_no,
            full_name=student.full_name,
            academic_year_id=link.academic_year_id,
            route_id=route.id,
            route_name=route.name,
            stop_id=link.stop_id,
            stop_name=stop.name if stop else None,
            created_at=link.created_at,
        )
        for link, student, route, stop in rows
    ]


@router.post("/assignments", response_model=TransportAssignmentOut, status_code=status.HTTP_201_CREATED)
def create_assignment(
    payload: TransportAssignmentCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> TransportAssignmentOut:
    student = db.get(Student, payload.student_id)
    if student is None or student.school_id != user.school_id or student.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الطالب غير موجود")
    year = db.get(AcademicYear, payload.academic_year_id)
    if year is None or year.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="السنة الدراسية غير موجودة")
    enrolled = db.scalar(
        select(Enrollment.id).where(
            Enrollment.school_id == user.school_id,
            Enrollment.student_id == student.id,
            Enrollment.academic_year_id == year.id,
            Enrollment.status == "active",
        )
    )
    if not enrolled:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="الطالب غير مسجل في هذه السنة الدراسية",
        )
    route = _get_route(db, user.school_id, payload.route_id)
    stop = None
    if payload.stop_id is not None:
        stop = db.get(RouteStop, payload.stop_id)
        if stop is None or stop.route_id != route.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="المحطة لا تتبع خط النقل المختار",
            )
    duplicate = db.scalar(
        select(StudentTransport.id).where(
            StudentTransport.student_id == student.id,
            StudentTransport.academic_year_id == year.id,
        )
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="الطالب مسجل في النقل لهذه السنة بالفعل",
        )

    link = StudentTransport(
        school_id=user.school_id,
        student_id=student.id,
        academic_year_id=year.id,
        route_id=route.id,
        stop_id=stop.id if stop else None,
    )
    db.add(link)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="assign_transport",
        entity="student_transport",
        entity_id=str(link.id),
        after={
            "student_id": student.id,
            "route_id": route.id,
            "stop_id": link.stop_id,
            "academic_year_id": year.id,
        },
    )
    db.commit()
    db.refresh(link)
    return TransportAssignmentOut(
        id=link.id,
        student_id=student.id,
        student_no=student.student_no,
        full_name=student.full_name,
        academic_year_id=year.id,
        route_id=route.id,
        route_name=route.name,
        stop_id=link.stop_id,
        stop_name=stop.name if stop else None,
        created_at=link.created_at,
    )


@router.delete("/assignments/{assignment_id}", response_model=Message)
def delete_assignment(
    assignment_id: int, user: User = Depends(manage), db: Session = Depends(get_db)
) -> Message:
    link = db.get(StudentTransport, assignment_id)
    if link is None or link.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="التسجيل غير موجود")
    before = {"student_id": link.student_id, "route_id": link.route_id}
    db.delete(link)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="remove_transport",
        entity="student_transport",
        entity_id=str(assignment_id),
        before=before,
    )
    db.commit()
    return Message(detail="تم إلغاء تسجيل الطالب في النقل")
