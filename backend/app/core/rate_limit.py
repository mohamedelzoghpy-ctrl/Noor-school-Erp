from __future__ import annotations

import ipaddress
import time
from collections import defaultdict, deque
from functools import lru_cache
from typing import Optional

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

_LIMIT = 100
_WINDOW = 60

# Brute-force protection for a single (account, IP) pair.
LOGIN_MAX_FAILURES = 10
LOGIN_FAILURE_WINDOW = 900  # 15 minutes

# fallback in-memory
_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_LOGIN_FAILURES: dict[str, deque[float]] = defaultdict(deque)
_TOUCHED_REDIS_KEYS: set[str] = set()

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


@lru_cache(maxsize=32)
def _parse_networks(raw: str) -> tuple:
    networks = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            networks.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            continue
    return tuple(networks)


def _in_networks(ip: str, networks: tuple) -> bool:
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(address in network for network in networks)


def _client_ip(request: Request) -> str:
    """Return the client IP, trusting forwarded headers only from known proxies."""
    peer = request.client.host if request.client else "unknown"
    raw_proxies = (get_settings().trusted_proxies or "").strip()
    networks = _parse_networks(raw_proxies)
    if networks and _in_networks(peer, networks):
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            ip = forwarded.split(",")[0].strip()
            if ip:
                return ip
        real_ip = request.headers.get("x-real-ip")
        if real_ip and real_ip.strip():
            return real_ip.strip()
    return peer


def _too_many(retry_after: float, detail: str = "طلبات كثيرة، حاول لاحقًا") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=detail,
        headers={"Retry-After": str(max(int(retry_after), 1))},
    )


def _redis_hit(client, rkey: str, limit: int, window: int) -> Optional[int]:
    """Increment a fixed-window counter; return retry-after seconds if over limit."""
    _TOUCHED_REDIS_KEYS.add(rkey)
    count = client.incr(rkey)
    if count == 1:
        client.expire(rkey, window)
    if count > limit:
        ttl = client.ttl(rkey)
        return ttl if ttl and ttl > 0 else window
    return None


def rate_limit(request: Request) -> None:
    key = f"ip:{_client_ip(request)}"
    client = _redis_client()
    if client is not None:
        try:
            retry = _redis_hit(client, f"rl:{key}", _LIMIT, _WINDOW)
            if retry is not None:
                raise _too_many(retry)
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
        raise _too_many(_WINDOW - (now - bucket[0]))
    bucket.append(now)


# ---------------------------------------------------------------- login brute force
def _login_key(request: Request, identifier: str) -> str:
    return f"login:{_client_ip(request)}:{identifier.strip().lower()}"


def check_login_throttle(request: Request, identifier: str) -> None:
    """Reject login attempts once this (account, IP) pair has failed too often."""
    key = _login_key(request, identifier)
    client = _redis_client()
    if client is not None:
        try:
            rkey = f"rl:{key}"
            _TOUCHED_REDIS_KEYS.add(rkey)
            count = int(client.get(rkey) or 0)
            if count >= LOGIN_MAX_FAILURES:
                ttl = client.ttl(rkey)
                raise _too_many(
                    ttl if ttl and ttl > 0 else LOGIN_FAILURE_WINDOW,
                    "محاولات دخول خاطئة كثيرة، حاول لاحقًا",
                )
            return
        except HTTPException:
            raise
        except Exception:
            _reset_redis_cache()

    now = time.time()
    bucket = _LOGIN_FAILURES[key]
    while bucket and bucket[0] < now - LOGIN_FAILURE_WINDOW:
        bucket.popleft()
    if len(bucket) >= LOGIN_MAX_FAILURES:
        raise _too_many(
            LOGIN_FAILURE_WINDOW - (now - bucket[0]),
            "محاولات دخول خاطئة كثيرة، حاول لاحقًا",
        )


def record_login_failure(request: Request, identifier: str) -> None:
    key = _login_key(request, identifier)
    client = _redis_client()
    if client is not None:
        try:
            rkey = f"rl:{key}"
            if _redis_hit(client, rkey, 10**9, LOGIN_FAILURE_WINDOW) is None:
                return
        except Exception:
            _reset_redis_cache()

    now = time.time()
    bucket = _LOGIN_FAILURES[key]
    while bucket and bucket[0] < now - LOGIN_FAILURE_WINDOW:
        bucket.popleft()
    bucket.append(now)


def clear_login_failures(request: Request, identifier: str) -> None:
    key = _login_key(request, identifier)
    _LOGIN_FAILURES.pop(key, None)
    client = _redis_client()
    if client is not None:
        try:
            client.delete(f"rl:{key}")
        except Exception:
            _reset_redis_cache()


def reset_rate_limit_state() -> None:
    """Clear in-memory counters and any Redis keys touched by this process (tests)."""
    _BUCKETS.clear()
    _LOGIN_FAILURES.clear()
    if not _TOUCHED_REDIS_KEYS:
        return
    client = _redis_client()
    if client is not None:
        for rkey in list(_TOUCHED_REDIS_KEYS):
            try:
                client.delete(rkey)
            except Exception:
                _reset_redis_cache()
                break
    _TOUCHED_REDIS_KEYS.clear()
