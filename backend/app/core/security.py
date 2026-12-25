from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Tuple

import jwt

from app.core.config import get_settings


class InvalidTokenError(Exception):
    """التوكن غير صالح أو منتهي الصلاحية."""


def hash_password(password: str) -> str:
    """تجزئة كلمة المرور بخوارزمية PBKDF2-SHA256 مع ملح عشوائي."""
    settings = get_settings()
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), settings.password_iterations
    ).hex()
    return f"pbkdf2_sha256${settings.password_iterations}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt, digest = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations)
        ).hex()
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, digest)


def _encode_token(
    user_id: int,
    school_id: int,
    role_code: Optional[str],
    token_type: str,
    expires_delta: timedelta,
    token_version: int = 0,
) -> Tuple[str, str, datetime]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + expires_delta
    jti = secrets.token_hex(16)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "school_id": school_id,
        "role": role_code,
        "type": token_type,
        "ver": token_version,
        "jti": jti,
        "iat": now,
        "exp": expires_at,
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, jti, expires_at


def create_access_token(
    user_id: int, school_id: int, role_code: Optional[str], token_version: int = 0
) -> Tuple[str, str, datetime]:
    settings = get_settings()
    return _encode_token(
        user_id,
        school_id,
        role_code,
        "access",
        timedelta(minutes=settings.access_token_minutes),
        token_version,
    )


def create_refresh_token(
    user_id: int, school_id: int, role_code: Optional[str], token_version: int = 0
) -> Tuple[str, str, datetime]:
    settings = get_settings()
    return _encode_token(
        user_id,
        school_id,
        role_code,
        "refresh",
        timedelta(days=settings.refresh_token_days),
        token_version,
    )


def decode_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc
