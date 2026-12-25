from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from typing import Optional

from app.core.config import get_settings

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Guardian, Notification, Student, StudentGuardian, User


def notify_user(
    db: Session,
    *,
    school_id: int,
    user_id: int,
    title: str,
    body: Optional[str] = None,
    category: str = "general",
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
) -> Notification:
    """يضيف إشعارًا داخليًا لمستخدم واحد داخل نفس المعاملة."""
    notification = Notification(
        school_id=school_id,
        user_id=user_id,
        title=title,
        body=body,
        category=category,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    db.add(notification)
    return notification


def notify_guardians(
    db: Session,
    *,
    school_id: int,
    student_id: int,
    title: str,
    body: Optional[str] = None,
    category: str = "general",
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
) -> int:
    """يرسل إشعارًا لحسابات البوابة المرتبطة بأولياء أمور الطالب. يعيد العدد."""
    user_ids = set(
        db.scalars(
            select(Guardian.user_id)
            .join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id)
            .where(
                Guardian.school_id == school_id,
                Guardian.user_id.is_not(None),
                StudentGuardian.student_id == student_id,
            )
        ).all()
    )
    if not user_ids:
        return 0
    active_ids = set(
        db.scalars(
            select(User.id).where(
                User.school_id == school_id,
                User.is_active.is_(True),
                User.id.in_(list(user_ids)),
            )
        ).all()
    )
    for user_id in active_ids:
        notify_user(
            db,
            school_id=school_id,
            user_id=user_id,
            title=title,
            body=body,
            category=category,
            entity_type=entity_type,
            entity_id=entity_id,
        )
    return len(active_ids)


def student_names(db: Session, school_id: int, student_ids: list[int]) -> dict[int, str]:
    """أسماء الطلاب لاستخدامها في نصوص الإشعارات."""
    if not student_ids:
        return {}
    rows = db.execute(
        select(Student.id, Student.full_name).where(
            Student.school_id == school_id, Student.id.in_(student_ids)
        )
    ).all()
    return {student_id: name for student_id, name in rows}


def send_email(to: str, subject: str, body: str) -> bool:
    """يرسل بريدًا إلكترونيًا عبر SMTP إن كانت الإعدادات موجودة. يعيد True при успех."""
    settings = get_settings()
    if not settings.smtp_host or not to:
        return False
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        if settings.smtp_use_tls:
            context = ssl.create_default_context()
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
                server.starttls(context=context)
                if settings.smtp_user:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
                if settings.smtp_user:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
        return True
    except Exception:
        return False
