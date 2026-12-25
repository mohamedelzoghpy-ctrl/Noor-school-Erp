from __future__ import annotations

from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.deps import get_authenticated_user, require_permissions
from app.core.queue import enqueue
from app.db.session import get_db
from app.models import Notification, User
from app.schemas.common import Message
from app.schemas.notifications import NotificationCreate, NotificationOut, UnreadCount
from app.services.audit import record_audit
from app.services.notifications import send_email

router = APIRouter(prefix="/notifications", tags=["notifications"])

manage = require_permissions("notifications.manage")


@router.get("", response_model=List[NotificationOut])
def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> List[Notification]:
    """إشعارات المستخدم الحالي فقط."""
    query = select(Notification).where(
        Notification.school_id == user.school_id, Notification.user_id == user.id
    )
    if unread_only:
        query = query.where(Notification.is_read.is_(False))
    return list(db.scalars(query.order_by(Notification.id.desc()).limit(limit)).all())


@router.get("/unread-count", response_model=UnreadCount)
def unread_count(
    user: User = Depends(get_authenticated_user), db: Session = Depends(get_db)
) -> UnreadCount:
    unread = db.scalar(
        select(func.count()).where(
            Notification.school_id == user.school_id,
            Notification.user_id == user.id,
            Notification.is_read.is_(False),
        )
    ) or 0
    return UnreadCount(unread=int(unread))


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(
    notification_id: int,
    user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> Notification:
    notification = db.get(Notification, notification_id)
    if (
        notification is None
        or notification.school_id != user.school_id
        or notification.user_id != user.id
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الإشعار غير موجود")
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(notification)
    return notification


@router.post("/read-all", response_model=Message)
def mark_all_read(
    user: User = Depends(get_authenticated_user), db: Session = Depends(get_db)
) -> Message:
    db.execute(
        update(Notification)
        .where(
            Notification.school_id == user.school_id,
            Notification.user_id == user.id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True, read_at=datetime.now(timezone.utc))
    )
    db.commit()
    return Message(detail="تم تعليم كل الإشعارات كمقروءة")


@router.post("", response_model=NotificationOut, status_code=status.HTTP_201_CREATED)
def send_notification(
    payload: NotificationCreate,
    user: User = Depends(manage),
    db: Session = Depends(get_db),
) -> Notification:
    target = db.get(User, payload.user_id)
    if target is None or target.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المستخدم غير موجود")
    notification = Notification(
        school_id=user.school_id,
        user_id=target.id,
        title=payload.title,
        body=payload.body,
        category=payload.category,
    )
    db.add(notification)
    db.flush()
    record_audit(
        db,
        school_id=user.school_id,
        user_id=user.id,
        action="send",
        entity="notification",
        entity_id=str(notification.id),
        after={"user_id": target.id, "title": payload.title, "category": payload.category},
    )
    db.commit()
    db.refresh(notification)
    if payload.send_email and target.email:
        enqueue(send_email, target.email, payload.title, payload.body or "")
    return notification
