from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.core.deps import require_permissions as require_permission
from app.models import AuditLog, User

router = APIRouter(prefix="/audit-logs", tags=["audit"])


@router.get("")
def list_audit_logs(
    entity: Optional[str] = Query(None),
    entity_id: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    user_id: Optional[int] = Query(None),
    q: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_permission("reports.view")),
    db: Session = Depends(get_db),
) -> list[dict]:
    stmt = select(AuditLog).where(AuditLog.school_id == current_user.school_id)
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            (AuditLog.entity.ilike(like))
            | (AuditLog.action.ilike(like))
            | (AuditLog.entity_id.ilike(like))
        )
    stmt = stmt.order_by(desc(AuditLog.created_at), desc(AuditLog.id)).offset(offset).limit(limit)
    rows = db.execute(stmt).scalars().all()
    return [
        {
            "id": row.id,
            "school_id": row.school_id,
            "user_id": row.user_id,
            "action": row.action,
            "entity": row.entity,
            "entity_id": row.entity_id,
            "before": row.before,
            "after": row.after,
            "ip": row.ip,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]