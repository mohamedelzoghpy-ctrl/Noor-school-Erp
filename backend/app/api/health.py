from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def liveness() -> dict:
    """فحص سريع بلا قاعدة بيانات: يستخدمه Docker healthcheck."""
    return {"status": "ok"}


@router.get("")
def health(db: Session = Depends(get_db)) -> dict:
    """فحص جاهزية: يتحقق من الاتصال بقاعدة البيانات."""
    settings = get_settings()
    database = "up"
    try:
        db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        database = "down"

    return {
        "status": "ok" if database == "up" else "degraded",
        "database": database,
        "app": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
    }
