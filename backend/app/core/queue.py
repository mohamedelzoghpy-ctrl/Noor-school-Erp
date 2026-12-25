from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _redis():
    settings = get_settings()
    url = (settings.redis_url or "").strip()
    if not url:
        return None
    try:
        import redis

        client = redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)
        client.ping()
        return client
    except Exception as exc:
        logger.warning("Redis غير متاح (%s): %s", url, exc)
        return None


def redis_available() -> bool:
    return _redis() is not None


def enqueue(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Optional[str]:
    """أضف مهمة إلى طابور RQ إن توفر Redis، وإلا نفّذها فورًا.

    يعيد معرّف المهمة (job id) إن أُضيفت إلى الطابور، أو None إن نُفّذت فورًا.
    """
    client = _redis()
    if client is None:
        try:
            func(*args, **kwargs)
        except Exception as exc:
            logger.exception("تنفيذ المهمة فورًا فشل: %s", exc)
        return None
    try:
        from rq import Queue

        queue = Queue("default", connection=client)
        job = queue.enqueue(func, *args, **kwargs)
        return getattr(job, "id", None)
    except Exception as exc:
        logger.exception("فشل إضافة المهمة إلى الطابور: %s", exc)
        try:
            func(*args, **kwargs)
        except Exception as fallback_exc:
            logger.exception("fallback متزامن فشل: %s", fallback_exc)
        return None


def get_queue():
    client = _redis()
    if client is None:
        return None
    from rq import Queue

    return Queue("default", connection=client)
