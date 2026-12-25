from __future__ import annotations

from typing import List, Optional, Set

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete as sa_delete
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import get_user_permissions, require_permissions
from app.core.security import hash_password
from app.db.session import get_db
from app.models import Permission, Role, RolePermission, User
from app.schemas.common import Message, Page
from app.schemas.users import RoleOut, UserCreate, UserOut, UserUpdate
from app.services.audit import record_audit, snapshot
from app.services.sessions import revoke_all_sessions

router = APIRouter(prefix="/users", tags=["users"])

view = require_permissions("users.view")
manage = require_permissions("users.manage")


def _role_permission_codes(db: Session, role_id: int) -> Set[str]:
    return set(
        db.execute(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_id)
        ).scalars().all()
    )


def _assert_can_grant(db: Session, actor: User, codes: Set[str]) -> None:
    """An actor may only grant permissions they already hold (blocks escalation)."""
    if not codes <= get_user_permissions(db, actor):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="لا يمكنك منح صلاحية لا تملكها",
        )


def _assert_can_assign_role(db: Session, actor: User, role_id: Optional[int]) -> None:
    if role_id is not None:
        _assert_can_grant(db, actor, _role_permission_codes(db, role_id))


@router.get("/roles", response_model=List[RoleOut])
def list_roles(
    user: User = Depends(view), db: Session = Depends(get_db)
) -> List[Role]:
    return list(
        db.scalars(
            select(Role).where(Role.school_id == user.school_id).order_by(Role.id)
        ).all()
    )


@router.get("", response_model=Page[UserOut])
def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(default=None),
    user: User = Depends(view),
    db: Session = Depends(get_db),
) -> Page[UserOut]:
    query = select(User).where(User.school_id == user.school_id)
    if search:
        like = f"%{search}%"
        query = query.where(
            or_(
                User.username.ilike(like),
                User.full_name.ilike(like),
                User.email.ilike(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(User.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return Page(
        items=[UserOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/permissions")
def list_permissions(
    user: User = Depends(view), db: Session = Depends(get_db)
) -> List[dict]:
    rows = db.scalars(select(Permission).order_by(Permission.module, Permission.code)).all()
    return [{"code": p.code, "module": p.module, "name_ar": p.name_ar} for p in rows]


@router.get("/roles/{role_id}/permissions")
def get_role_permissions(
    role_id: int, user: User = Depends(view), db: Session = Depends(get_db)
) -> List[str]:
    role = db.get(Role, role_id)
    if role is None or role.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الدور غير موجود")
    rows = db.execute(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role_id)
    ).scalars().all()
    return list(rows)


@router.put("/roles/{role_id}/permissions")
def set_role_permissions(
    role_id: int,
    payload: List[str],
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Message:
    role = db.get(Role, role_id)
    if role is None or role.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الدور غير موجود")
    if role.id == user.role_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="لا يمكنك تعديل صلاحيات دورك",
        )
    perms = {p.code: p for p in db.scalars(select(Permission)).all()}
    before = sorted(_role_permission_codes(db, role_id))
    _assert_can_grant(db, user, set(before))
    wanted = [code for code in dict.fromkeys(payload) if code in perms]
    _assert_can_grant(db, user, set(wanted))
    # clear existing
    db.execute(sa_delete(RolePermission).where(RolePermission.role_id == role_id))
    granted: list[str] = []
    for code in dict.fromkeys(payload):
        p = perms.get(code)
        if p is not None:
            db.add(RolePermission(role_id=role_id, permission_id=p.id))
            granted.append(code)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update_permissions",
        entity="role",
        entity_id=str(role.id),
        before={"permissions": before},
        after={"permissions": sorted(granted)},
    )
    db.commit()
    return Message(detail="تم تحديث صلاحيات الدور")


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> UserOut:
    _validate_role(db, user.school_id, payload.role_id)
    _assert_can_assign_role(db, user, payload.role_id)
    exists = db.scalar(
        select(User.id).where(
            User.school_id == user.school_id,
            func.lower(User.username) == payload.username.strip().lower(),
        )
    )
    if exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="اسم المستخدم مستخدم بالفعل"
        )

    new_user = User(
        school_id=user.school_id,
        role_id=payload.role_id,
        username=payload.username,
        full_name=payload.full_name,
        email=payload.email,
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        is_active=payload.is_active,
        must_change_password=True,
    )
    db.add(new_user)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="create",
        entity="user",
        entity_id=str(new_user.id),
        after=snapshot(new_user, ["username", "full_name", "role_id", "is_active"]),
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="اسم المستخدم مستخدم بالفعل"
        ) from exc
    db.refresh(new_user)
    return UserOut.model_validate(new_user)


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> UserOut:
    target = db.get(User, user_id)
    if target is None or target.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المستخدم غير موجود")

    data = payload.model_dump(exclude_unset=True)
    if target.id == user.id and data.get("is_active") is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="لا يمكنك إيقاف حسابك"
        )
    if target.id == user.id and data.get("role_id") != target.role_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="لا يمكنك تغيير دورك"
        )
    if target.role_id is not None:
        _assert_can_grant(db, user, _role_permission_codes(db, target.role_id))
    if "role_id" in data:
        _validate_role(db, user.school_id, data["role_id"])
        _assert_can_assign_role(db, user, data["role_id"])

    before = snapshot(target, ["full_name", "email", "phone", "role_id", "is_active"])
    password_changed = False
    if "password" in data:
        password = data.pop("password")
        if password:
            target.password_hash = hash_password(password)
            target.must_change_password = True
            password_changed = True

    was_active = target.is_active
    for field, value in data.items():
        setattr(target, field, value)

    after = snapshot(target, ["full_name", "email", "phone", "role_id", "is_active"])
    if password_changed:
        after["password_changed"] = True
    # An admin password reset or deactivation ends every existing session
    # (and keeps them revoked if the account is later re-activated).
    if password_changed or (was_active and not target.is_active):
        revoke_all_sessions(db, target)

    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="update",
        entity="user",
        entity_id=str(target.id),
        before=before,
        after=after,
    )
    db.commit()
    db.refresh(target)
    return UserOut.model_validate(target)


def _validate_role(db: Session, school_id: int, role_id: Optional[int]) -> None:
    if role_id is None:
        return
    role = db.get(Role, role_id)
    if role is None or role.school_id != school_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="الدور غير صالح"
        )
