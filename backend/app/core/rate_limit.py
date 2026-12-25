from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Optional

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

_LIMIT = 100
_WINDOW = 60

# fallback in-memory
_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


_REDIS_CLIENT = None
_REDIS_CHECKED = False


def _redis_client():
    global _REDIS_CLIENT, _REDIS_CHECKED
    if _REDIS_CHECKED:
        return _REDIS_CLIENT
    _REDIS_CHECKED = True
    settings = get_settings()
    url = (settings.redis_url or "").strip()
    if not url:
        return None
    try:
        import redis

        client = redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)
        client.ping()
        _REDIS_CLIENT = client
        return client
    except Exception:
        _REDIS_CLIENT = None
        return None


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def rate_limit(request: Request) -> None:
    key = _client_ip(request)
    client = _redis_client()
    if client is not None:
        try:
            rkey = f"rl:{key}"
            count = client.incr(rkey)
            if count == 1:
                client.expire(rkey, _WINDOW)
            if count > _LIMIT:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="طلبات كثيرة، حاول لاحقًا",
                )
            return
        except HTTPException:
            raise
        except Exception:
            # fall through to in-memory
            pass

    now = time.time()
    bucket = _BUCKETS[key]
    while bucket and bucket[0] < now - _WINDOW:
        bucket.popleft()
    if len(bucket) >= _LIMIT:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="طلبات كثيرة، حاول لاحقًا",
        )
    bucket.append(now)