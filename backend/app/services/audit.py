from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, Iterable, Optional

from sqlalchemy.orm import Session

from app.models import AuditLog


def record_audit(
    db: Session,
    *,
    school_id: Optional[int],
    user_id: Optional[int],
    action: str,
    entity: Optional[str] = None,
    entity_id: Optional[str] = None,
    before: Optional[Dict[str, Any]] = None,
    after: Optional[Dict[str, Any]] = None,
) -> None:
    """يضيف سجل تدقيق داخل نفس معاملة العملية."""
    db.add(
        AuditLog(
            school_id=school_id,
            user_id=user_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            before=before,
            after=after,
        )
    )


def snapshot(obj: Any, fields: Iterable[str]) -> Dict[str, Any]:
    """لقطة JSON-آمنة من حقول كائن لسجل التدقيق."""
    result: Dict[str, Any] = {}
    for field in fields:
        value = getattr(obj, field, None)
        if isinstance(value, (date, datetime)):
            value = value.isoformat()
        elif value is not None and not isinstance(value, (str, int, float, bool)):
            value = str(value)
        result[field] = value
    return result
