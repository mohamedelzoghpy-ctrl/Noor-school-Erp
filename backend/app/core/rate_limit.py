from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

_LIMIT = 100
_WINDOW = 60

# fallback in-memory
_BUCKETS: dict[str, deque[float]] = defaultdict(deque)

_REDIS_CLIENT = None
_REDIS_CHECKED_AT = 0.0
_REDIS_RETRY_SECONDS = 5.0


def _reset_redis_cache() -> None:
    global _REDIS_CLIENT, _REDIS_CHECKED_AT
    _REDIS_CLIENT = None
    _REDIS_CHECKED_AT = 0.0


def _redis_client():
    global _REDIS_CLIENT, _REDIS_CHECKED_AT
    now = time.time()
    # retry periodically instead of caching a permanent failure
    if _REDIS_CLIENT is None and (now - _REDIS_CHECKED_AT) < _REDIS_RETRY_SECONDS:
        return None
    if _REDIS_CLIENT is not None:
        return _REDIS_CLIENT
    _REDIS_CHECKED_AT = now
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
    # handle proxies: prefer forwarded headers
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # first IP in the list is the original client
        ip = forwarded.split(",")[0].strip()
        if ip:
            return ip
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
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
            # Redis failed at runtime: reset cache so we retry next time
            _reset_redis_cache()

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