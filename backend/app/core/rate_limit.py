from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_LIMIT = 100
_WINDOW = 60


def rate_limit(request: Request) -> None:
    key = request.client.host if request.client else "unknown"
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
