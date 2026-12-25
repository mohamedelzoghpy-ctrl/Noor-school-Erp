from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import School

DEFAULT_SCHOOL_TIMEZONE = "Africa/Cairo"


def _zone(tz_name: str | None):
    name = (tz_name or DEFAULT_SCHOOL_TIMEZONE).strip() or DEFAULT_SCHOOL_TIMEZONE
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def today_in(tz_name: str | None) -> date:
    """Return today's date in the given IANA timezone (fallback: UTC)."""
    return datetime.now(_zone(tz_name)).date()


def school_today(db: Session, school_id: int) -> date:
    """Return today's date in the school's configured timezone."""
    tz_name = db.scalar(select(School.timezone).where(School.id == school_id))
    return today_in(tz_name)
