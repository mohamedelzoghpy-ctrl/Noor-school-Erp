from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.cookies import (
    clear_auth_cookies,
    enforce_csrf_for_cookie_auth,
    set_auth_cookies,
)
from app.core.deps import get_current_user, get_user_permissions
from app.core.rate_limit import (
    check_login_throttle,
    clear_login_failures,
    rate_limit,
    record_login_failure,
)
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.db.session import get_db
from app.models import RefreshToken, School, User
from app.schemas.auth import (
    AuthResponse,
    BootstrapRequest,
    BootstrapStatus,
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    MeOut,
    RefreshRequest,
    SchoolOut,
    TokenPair,
)
from app.schemas.common import Message
from app.services.audit import record_audit
from app.services.numbering import acquire_bootstrap_lock
from app.services.sessions import purge_expired_tokens, revoke_all_sessions
from app.services.setup import create_school_with_admin

router = APIRouter(prefix="/auth", tags=["auth"])

# Verified against unknown usernames so that login timing does not reveal whether
# an account exists. Uses the same hashing parameters as real accounts.
_DUMMY_PASSWORD_HASH = hash_password("timing-equalizer-not-a-real-password")


def _issue_tokens(db: Session, user: User) -> TokenPair:
    settings = get_settings()
    purge_expired_tokens(db, user.id)
    version = user.token_version or 0
    access_token, _, _ = create_access_token(user.id, user.school_id, user.role_code, version)
    refresh_token, jti, expires_at = create_refresh_token(
        user.id, user.school_id, user.role_code, version
    )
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
def bootstrap(
    payload: BootstrapRequest,
    response: Response,
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit),
) -> AuthResponse:
    """الإعداد الأول: ينشئ المدرسة والمدير العام. يعمل مرة واحدة فقط."""
    # Serialize concurrent bootstrap attempts; the lock is released on commit.
    acquire_bootstrap_lock(db)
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
    set_auth_cookies(response, tokens.access_token, tokens.refresh_token)
    return AuthResponse(**tokens.model_dump(), user=_build_me(db, admin))


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit),
) -> AuthResponse:
    identifier = f"{(payload.school_code or '').strip().lower()}:{payload.username.strip().lower()}"
    check_login_throttle(request, identifier)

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

    user = None
    if school is not None:
        user = db.scalar(
            select(User)
            .where(
                User.school_id == school.id,
                func.lower(User.username) == payload.username.strip().lower(),
            )
            .order_by(User.id)
            .limit(1)
        )

    password_ok = verify_password(
        payload.password, user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
    )
    if user is None or not password_ok:
        record_login_failure(request, identifier)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="اسم المستخدم أو كلمة المرور غير صحيحة",
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="الحساب موقوف")

    clear_login_failures(request, identifier)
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
    set_auth_cookies(response, tokens.access_token, tokens.refresh_token)
    return AuthResponse(**tokens.model_dump(), user=_build_me(db, user))


@router.post("/refresh", response_model=TokenPair)
def refresh(
    payload: RefreshRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit),
) -> TokenPair:
    """يدوّر رمز التحديث: يلغي القديم ويصدر زوجًا جديدًا.

    يقبل الرمز من الجسم (API) أو من كوكي HttpOnly (المتصفح مع ترويسة CSRF).
    إعادة استخدام رمز مُدوَّر تُعامَل كسرقة محتملة: تُلغى كل جلسات المستخدم.
    """
    settings = get_settings()
    refresh_token = payload.refresh_token
    via_cookie = False
    if not refresh_token and settings.cookie_auth_enabled:
        refresh_token = request.cookies.get(settings.refresh_cookie_name)
        via_cookie = bool(refresh_token)
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="رمز التحديث غير صالح"
        )
    if via_cookie:
        enforce_csrf_for_cookie_auth(request)
    try:
        data = decode_token(refresh_token)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="رمز التحديث غير صالح"
        ) from exc

    if data.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="رمز التحديث غير صالح"
        )

    stored = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.jti == data.get("jti"))
        .with_for_update()
    )
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="رمز التحديث منتهي أو ملغى"
        )

    if stored.revoked_at is not None:
        user = db.get(User, stored.user_id)
        if user is not None:
            revoke_all_sessions(db, user)
            db.commit()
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
    if int(data.get("ver", 0) or 0) != (user.token_version or 0):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="رمز التحديث منتهي أو ملغى"
        )

    stored.revoked_at = datetime.now(timezone.utc)
    tokens = _issue_tokens(db, user)
    db.commit()
    set_auth_cookies(response, tokens.access_token, tokens.refresh_token)
    return tokens


@router.post("/logout", response_model=Message)
def logout(
    payload: LogoutRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit),
) -> Message:
    """تسجيل الخروج يلغي جلسات المستخدم كلها (access و refresh) ويمسح الكوكيز."""
    settings = get_settings()
    refresh_token = payload.refresh_token or request.cookies.get(settings.refresh_cookie_name)
    clear_auth_cookies(response)
    if not refresh_token:
        return Message(detail="تم تسجيل الخروج")
    try:
        data = decode_token(refresh_token)
    except InvalidTokenError:
        return Message(detail="تم تسجيل الخروج")

    if data.get("type") == "refresh":
        stored = db.scalar(select(RefreshToken).where(RefreshToken.jti == data.get("jti")))
        user = db.get(User, stored.user_id) if stored is not None else None
        if user is None:
            try:
                user = db.get(User, int(data.get("sub")))
            except (TypeError, ValueError):
                user = None
        if user is not None:
            revoke_all_sessions(db, user)
            db.commit()
    return Message(detail="تم تسجيل الخروج")


@router.post("/change-password", response_model=TokenPair)
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit),
) -> TokenPair:
    """يغيّر المستخدم كلمة مروره بنفسه، ويُلغي كل الجلسات السابقة.

    متاح للمستخدمين المطالَبين بتغيير كلمة المرور (must_change_password).
    """
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="كلمة المرور الحالية غير صحيحة",
        )
    if payload.new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="كلمة المرور الجديدة يجب أن تختلف عن كلمة المرور الحالية",
        )
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    revoke_all_sessions(db, user)
    tokens = _issue_tokens(db, user)
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="change_password",
        entity="user",
        entity_id=str(user.id),
    )
    db.commit()
    set_auth_cookies(response, tokens.access_token, tokens.refresh_token)
    return tokens


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> MeOut:
    return _build_me(db, user)
