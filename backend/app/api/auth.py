from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import get_current_user, get_user_permissions
from app.core.rate_limit import rate_limit
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_password,
)
from app.db.session import get_db
from app.models import RefreshToken, School, User
from app.schemas.auth import (
    AuthResponse,
    BootstrapRequest,
    BootstrapStatus,
    LoginRequest,
    LogoutRequest,
    MeOut,
    RefreshRequest,
    SchoolOut,
    TokenPair,
)
from app.schemas.common import Message
from app.services.audit import record_audit
from app.services.setup import create_school_with_admin

router = APIRouter(prefix="/auth", tags=["auth"])


def _issue_tokens(db: Session, user: User) -> TokenPair:
    settings = get_settings()
    access_token, _, _ = create_access_token(user.id, user.school_id, user.role_code)
    refresh_token, jti, expires_at = create_refresh_token(user.id, user.school_id, user.role_code)
    db.add(RefreshToken(user_id=user.id, jti=jti, expires_at=expires_at))
    return TokenPair(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_minutes * 60,
    )


def _build_me(db: Session, user: User) -> MeOut:
    return MeOut(
        id=user.id,
        school_id=user.school_id,
        username=user.username,
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        role_id=user.role_id,
        role_code=user.role_code,
        role_name=user.role_name,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        permissions=sorted(get_user_permissions(db, user)),
        school=SchoolOut.model_validate(user.school),
    )


@router.get("/bootstrap/status", response_model=BootstrapStatus)
def bootstrap_status(db: Session = Depends(get_db)) -> BootstrapStatus:
    total = db.scalar(select(func.count()).select_from(School)) or 0
    return BootstrapStatus(needs_setup=total == 0)


@router.post("/bootstrap", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def bootstrap(payload: BootstrapRequest, db: Session = Depends(get_db), _rl: None = Depends(rate_limit)) -> AuthResponse:
    """الإعداد الأول: ينشئ المدرسة والمدير العام. يعمل مرة واحدة فقط."""
    total = db.scalar(select(func.count()).select_from(School)) or 0
    if total > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="تم إعداد النظام مسبقًا"
        )

    school, admin = create_school_with_admin(
        db,
        school_name=payload.school_name,
        school_code=payload.school_code,
        admin_username=payload.admin_username,
        admin_password=payload.admin_password,
        admin_full_name=payload.admin_full_name,
    )
    tokens = _issue_tokens(db, admin)
    record_audit(
        db,
        school_id=school.id,
        user_id=admin.id,
        action="bootstrap",
        entity="school",
        entity_id=str(school.id),
    )
    db.commit()
    db.refresh(admin)
    return AuthResponse(**tokens.model_dump(), user=_build_me(db, admin))


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db), _rl: None = Depends(rate_limit)) -> AuthResponse:
    school = None
    if payload.school_code:
        code = payload.school_code.strip()
        school = db.scalar(select(School).where(func.lower(School.code) == code.lower()))
    else:
        schools = db.scalars(select(School)).all()
        if len(schools) == 1:
            school = schools[0]
        elif len(schools) > 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="أدخل رمز المدرسة"
            )

    if school is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="اسم المستخدم أو كلمة المرور غير صحيحة"
        )

    user = db.scalar(
        select(User).where(User.school_id == school.id, User.username == payload.username)
    )
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="اسم المستخدم أو كلمة المرور غير صحيحة"
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="الحساب موقوف")

    user.last_login_at = datetime.now(timezone.utc)
    tokens = _issue_tokens(db, user)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="login",
        entity="user",
        entity_id=str(user.id),
    )
    db.commit()
    db.refresh(user)
    return AuthResponse(**tokens.model_dump(), user=_build_me(db, user))


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenPair:
    """يدوّر رمز التحديث: يلغي القديم ويصدر زوجًا جديدًا."""
    try:
        data = decode_token(payload.refresh_token)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="رمز التحديث غير صالح"
        ) from exc

    if data.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="رمز التحديث غير صالح"
        )

    stored = db.scalar(select(RefreshToken).where(RefreshToken.jti == data.get("jti")))
    if stored is None or stored.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="رمز التحديث منتهي أو ملغى"
        )

    expires_at = stored.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="رمز التحديث منتهي أو ملغى"
        )

    user = db.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="الحساب غير متاح"
        )

    stored.revoked_at = datetime.now(timezone.utc)
    tokens = _issue_tokens(db, user)
    db.commit()
    return tokens


@router.post("/logout", response_model=Message)
def logout(payload: LogoutRequest, db: Session = Depends(get_db)) -> Message:
    try:
        data = decode_token(payload.refresh_token)
    except InvalidTokenError:
        return Message(detail="تم تسجيل الخروج")

    if data.get("type") == "refresh":
        stored = db.scalar(select(RefreshToken).where(RefreshToken.jti == data.get("jti")))
        if stored is not None and stored.revoked_at is None:
            stored.revoked_at = datetime.now(timezone.utc)
            db.commit()
    return Message(detail="تم تسجيل الخروج")


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> MeOut:
    return _build_me(db, user)
