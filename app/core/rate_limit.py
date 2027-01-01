"""Tiny in-memory sliding-window rate limiter (single-process Sprite)."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Request

from app.core.errors import ApiError

_windows: dict[str, deque[float]] = defaultdict(deque)


def rate_limit(key: str, limit: int, window_seconds: int = 60) -> None:
    now = time.monotonic()
    q = _windows[key]
    while q and q[0] <= now - window_seconds:
        q.popleft()
    if len(q) >= limit:
        raise ApiError(429, "rate_limited", f"Too many requests. Limit is {limit} per minute.")
    q.append(now)


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"
