from __future__ import annotations

import hmac
import secrets

from fastapi import HTTPException, Request, Response, status

from app.core.config import get_settings

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def csrf_header_ok(request: Request) -> bool:
    """Double-submit check: header must match the readable CSRF cookie."""
    settings = get_settings()
    cookie = request.cookies.get(settings.csrf_cookie_name) or ""
    header = request.headers.get(settings.csrf_header_name) or ""
    return bool(cookie) and bool(header) and hmac.compare_digest(cookie, header)


def enforce_csrf_for_cookie_auth(request: Request) -> None:
    """Cookie-authenticated state changes must carry the CSRF header."""
    if request.method.upper() in UNSAFE_METHODS and not csrf_header_ok(request):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="رمز CSRF غير صالح"
        )


def set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    """Store tokens in HttpOnly cookies (refresh cookie limited to /auth paths)."""
    settings = get_settings()
    if not settings.cookie_auth_enabled:
        return
    secure = settings.cookie_secure
    response.set_cookie(
        settings.access_cookie_name,
        access_token,
        max_age=settings.access_token_minutes * 60,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )
    response.set_cookie(
        settings.refresh_cookie_name,
        refresh_token,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/api/v1/auth",
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        secrets.token_urlsafe(32),
        max_age=settings.refresh_token_days * 86400,
        httponly=False,
        samesite="lax",
        secure=secure,
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(settings.access_cookie_name, path="/")
    response.delete_cookie(settings.refresh_cookie_name, path="/api/v1/auth")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
