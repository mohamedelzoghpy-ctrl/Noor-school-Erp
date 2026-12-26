from __future__ import annotations

from typing import Callable, Set

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.cookies import enforce_csrf_for_cookie_auth
from app.core.security import InvalidTokenError, decode_token
from app.db.session import get_db
from app.models import Permission, RolePermission, User

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate the bearer token or the HttpOnly session cookie.

    Cookie-authenticated state changes must carry the CSRF header.
    Does not enforce password change yet.
    """
    settings = get_settings()
    token = credentials.credentials if credentials is not None else None
    via_cookie = False
    if token is None and settings.cookie_auth_enabled:
        token = request.cookies.get(settings.access_cookie_name)
        via_cookie = bool(token)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="مطلوب تسجيل الدخول",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if via_cookie:
        enforce_csrf_for_cookie_auth(request)
    try:
        payload = decode_token(token)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="جلسة غير صالحة، سجّل الدخول من جديد",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="نوع التوكن غير صحيح")

    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="توكن غير صالح") from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="الحساب غير متاح")

    token_version = int(payload.get("ver", 0) or 0)
    if token_version != (user.token_version or 0):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="انتهت الجلسة، سجّل الدخول من جديد",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_authenticated_user(user: User = Depends(get_current_user)) -> User:
    """Like get_current_user, but blocks users who must change their password first."""
    if user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="يجب تغيير كلمة المرور قبل استخدام النظام",
            headers={"X-Password-Change-Required": "1"},
        )
    return user


def get_user_permissions(db: Session, user: User) -> Set[str]:
    if user.role_id is None:
        return set()
    rows = db.execute(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == user.role_id)
    ).scalars().all()
    return set(rows)


def require_any_permission(*accepted: str) -> Callable[..., User]:
    """بوابة صلاحيات: تسمح الطلب إذا ملك المستخدم أي صلاحية من المطلوب."""

    def dependency(
        user: User = Depends(get_authenticated_user),
        db: Session = Depends(get_db),
    ) -> User:
        granted = get_user_permissions(db, user)
        if not any(code in granted for code in accepted):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ليس لديك صلاحية لهذا الإجراء",
            )
        return user

    return dependency


def require_permissions(*required: str) -> Callable[..., User]:
    """بوابة صلاحيات: ترفض الطلب ما لم يملك المستخدم كل الصلاحيات المطلوبة."""

    def dependency(
        user: User = Depends(get_authenticated_user),
        db: Session = Depends(get_db),
    ) -> User:
        granted = get_user_permissions(db, user)
        if not all(code in granted for code in required):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ليس لديك صلاحية لهذا الإجراء",
            )
        return user

    return dependency
