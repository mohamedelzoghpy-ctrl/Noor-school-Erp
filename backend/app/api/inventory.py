from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import require_permissions
from app.core.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    paginate,
    paginate_scalars,
    pagination_headers,
)
from app.db.session import get_db
from app.models import InventoryItem, StockMovement, Student, User
from app.schemas.inventory import (
    InventoryItemCreate,
    InventoryItemOut,
    InventoryItemUpdate,
    MovementCreate,
    MovementOut,
)
from app.services.audit import record_audit, snapshot

router = APIRouter(prefix="/inventory", tags=["inventory"])

view = require_permissions("inventory.view")
manage = require_permissions("inventory.manage")

ITEM_FIELDS = [
    "name",
    "category",
    "sku",
    "unit",
    "unit_price",
    "stock_qty",
    "reorder_level",
    "is_active",
]


def _get_item(db: Session, school_id: int, item_id: int) -> InventoryItem:
    item = db.get(InventoryItem, item_id)
    if item is None or item.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الصنف غير موجود")
    return item


def _movement_out(
    movement: StockMovement, item: InventoryItem, student_no: Optional[str] = None
) -> MovementOut:
    return MovementOut(
        id=movement.id,
        item_id=movement.item_id,
        item_name=item.name,
        movement_type=movement.movement_type,
        quantity=movement.quantity,
        unit_price=movement.unit_price,
        reason=movement.reason,
        reference=movement.reference,
        student_id=movement.student_id,
        student_no=student_no,
        stock_qty=item.stock_qty,
        created_at=movement.created_at,
    )


@router.get("/items", response_model=List[InventoryItemOut])
def list_items(
    response: Response,
    search: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    active_only: bool = Query(default=True),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> List[InventoryItem]:
    query = select(InventoryItem).where(InventoryItem.school_id == user.school_id)
    if active_only:
        query = query.where(InventoryItem.is_active.is_(True))
    if category is not None:
        query = query.where(InventoryItem.category == category)
    if search:
        like = f"%{search}%"
        query = query.where(
            or_(InventoryItem.name.ilike(like), InventoryItem.sku.ilike(like))
        )
    rows, total = paginate_scalars(db, query, page, page_size, InventoryItem.name, InventoryItem.id)
    pagination_headers(response, total, page, page_size)
    return rows


@router.post("/items", response_model=InventoryItemOut, status_code=status.HTTP_201_CREATED)
def create_item(
    payload: InventoryItemCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> InventoryItem:
    duplicate = db.scalar(
        select(InventoryItem.id).where(
            InventoryItem.school_id == user.school_id, InventoryItem.name == payload.name
        )
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="اسم الصنف مستخدم بالفعل")
    item = InventoryItem(school_id=user.school_id, **payload.model_dump())
    db.add(item)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="inventory_item",
        entity_id=str(item.id),
        after=snapshot(item, ITEM_FIELDS),
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="اسم الصنف مستخدم بالفعل"
        ) from exc
    db.refresh(item)
    return item


@router.patch("/items/{item_id}", response_model=InventoryItemOut)
def update_item(
    item_id: int,
    payload: InventoryItemUpdate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> InventoryItem:
    item = _get_item(db, user.school_id, item_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] != item.name:
        duplicate = db.scalar(
            select(InventoryItem.id).where(
                InventoryItem.school_id == user.school_id,
                InventoryItem.name == data["name"],
                InventoryItem.id != item.id,
            )
        )
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="اسم الصنف مستخدم بالفعل"
            )
    before = snapshot(item, ITEM_FIELDS)
    for field, value in data.items():
        setattr(item, field, value)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="inventory_item",
        entity_id=str(item.id),
        before=before,
        after=snapshot(item, ITEM_FIELDS),
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="اسم الصنف مستخدم بالفعل"
        ) from exc
    db.refresh(item)
    return item


@router.get("/movements", response_model=List[MovementOut])
def list_movements(
    response: Response,
    item_id: Optional[int] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: Optional[int] = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    limit: Optional[int] = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> List[MovementOut]:
    """حركات المخزون (الأحدث أولًا).

    ``page``/``page_size`` للترقيم، و``limit`` اسم قديم لـ ``page_size``
    (يُستخدم عندما لا يُمرَّر ``page_size`` صراحةً).
    """
    query = (
        select(StockMovement, InventoryItem)
        .join(InventoryItem, InventoryItem.id == StockMovement.item_id)
        .where(StockMovement.school_id == user.school_id)
    )
    if item_id is not None:
        query = query.where(StockMovement.item_id == item_id)
    effective_size = page_size or limit or DEFAULT_PAGE_SIZE
    rows, total = paginate(db, query, page, effective_size, StockMovement.id.desc())
    pagination_headers(response, total, page, effective_size)
    student_ids = {movement.student_id for movement, _ in rows if movement.student_id}
    student_numbers: dict[int, str] = {}
    if student_ids:
        student_numbers = dict(
            db.execute(
                select(Student.id, Student.student_no).where(Student.id.in_(student_ids))
            ).all()
        )
    return [
        _movement_out(movement, item, student_numbers.get(movement.student_id or 0))
        for movement, item in rows
    ]


@router.post("/movements", response_model=MovementOut, status_code=status.HTTP_201_CREATED)
def create_movement(
    payload: MovementCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> MovementOut:
    """حركة مخزون: استلام يزيد الرصيد، وصرف/بيع ينقصه ولا يسمح برصيد سالب."""
    item = _get_item(db, user.school_id, payload.item_id)
    if payload.movement_type == "out" and payload.quantity > item.stock_qty:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"الرصيد المتاح {item.stock_qty} فقط",
        )
    student_no: Optional[str] = None
    if payload.student_id is not None:
        student = db.get(Student, payload.student_id)
        if student is None or student.school_id != user.school_id or student.deleted_at is not None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الطالب غير موجود")
        student_no = student.student_no

    if payload.movement_type == "in":
        item.stock_qty += payload.quantity
    else:
        item.stock_qty -= payload.quantity

    movement = StockMovement(
        school_id=user.school_id,
        item_id=item.id,
        movement_type=payload.movement_type,
        quantity=payload.quantity,
        unit_price=payload.unit_price if payload.unit_price is not None else item.unit_price,
        reason=payload.reason,
        reference=payload.reference,
        student_id=payload.student_id,
        created_by=user.id,
    )
    db.add(movement)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="stock_movement",
        entity="inventory_item",
        entity_id=str(item.id),
        after={
            "movement_type": movement.movement_type,
            "quantity": movement.quantity,
            "stock_qty": item.stock_qty,
            "student_id": movement.student_id,
        },
    )
    db.commit()
    db.refresh(movement)
    db.refresh(item)
    return _movement_out(movement, item, student_no)
