from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, func, update
from sqlalchemy.orm import Session

from app.models import RefreshToken, User


def purge_expired_tokens(db: Session, user_id: int | None = None) -> int:
    """Delete refresh tokens whose expiry has passed; they can no longer be used."""
    stmt = delete(RefreshToken).where(RefreshToken.expires_at < func.now())
    if user_id is not None:
        stmt = stmt.where(RefreshToken.user_id == user_id)
    result = db.execute(stmt)
    return int(result.rowcount or 0)


def revoke_all_sessions(db: Session, user: User) -> None:
    """Invalidate every access and refresh token ever issued to the user.

    Bumping ``token_version`` makes all existing access tokens fail the version
    check in ``get_current_user``; revoking the refresh rows stops new tokens
    from being minted. Must be committed by the caller.
    """
    now = datetime.now(timezone.utc)
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    user.token_version = (user.token_version or 0) + 1
