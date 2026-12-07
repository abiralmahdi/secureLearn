"""Cache-backed throttling for authentication and registration endpoints.

This is intentionally simple: two counters per action (one keyed by client IP and
one by the submitted identifier) stop both single-IP brute force and distributed
attacks against one account. A successful login clears the identifier counter.

For multi-process deployments configure a shared cache (Redis/Memcached);
LocMemCache only throttles within one worker process.
"""
from __future__ import annotations

import time

from django.conf import settings
from django.core.cache import cache

from apps.common.utils import client_ip


def _norm(identifier: str | None) -> str:
    return (identifier or "").strip().lower()[:190]


def _counter_keys(action: str, request, identifier: str | None) -> list[str]:
    ip = client_ip(request) or "unknown"
    ident = _norm(identifier) or "unknown"
    return [
        f"rl:{action}:ip:{ip}",
        f"rl:{action}:id:{ident}",
    ]


def _lock_keys(action: str, request, identifier: str | None) -> list[str]:
    return [f"{key}:lock" for key in _counter_keys(action, request, identifier)]


def lockout_remaining(action: str, request, identifier: str | None) -> int:
    now = time.time()
    remaining = 0
    for key in _lock_keys(action, request, identifier):
        until = cache.get(key)
        if until and until > now:
            remaining = max(remaining, int(until - now))
    return remaining


def register_failure(
    action: str,
    request,
    identifier: str | None,
    *,
    limit: int,
    window: int,
    lockout: int,
) -> int:
    """Record a failed attempt. Returns remaining lockout seconds (0 if none)."""
    now = time.time()
    remaining = 0
    for key in _counter_keys(action, request, identifier):
        count = cache.get(key, 0)
        try:
            count = int(count)
        except (TypeError, ValueError):
            count = 0
        count += 1
        cache.set(key, count, timeout=max(window, lockout))
        if count >= limit:
            lock_key = f"{key}:lock"
            cache.set(lock_key, now + lockout, timeout=lockout)
            remaining = max(remaining, lockout)
    return remaining


def clear_identifier_failures(action: str, request, identifier: str | None) -> None:
    ip = client_ip(request) or "unknown"
    ident = _norm(identifier) or "unknown"
    cache.delete(f"rl:{action}:id:{ident}")
    cache.delete(f"rl:{action}:id:{ident}:lock")


def is_rate_limited(
    action: str,
    request,
    identifier: str | None,
    *,
    limit: int,
    window: int,
) -> bool:
    """Check submission counters (used for registration / reset endpoints)."""
    for key in _counter_keys(action, request, identifier):
        count = cache.get(key, 0)
        try:
            if int(count) >= limit:
                return True
        except (TypeError, ValueError):
            continue
    return False


def record_attempt(action: str, request, identifier: str | None, window: int) -> None:
    for key in _counter_keys(action, request, identifier):
        count = cache.get(key, 0)
        try:
            count = int(count)
        except (TypeError, ValueError):
            count = 0
        cache.set(key, count + 1, timeout=window)


def login_limit_settings() -> dict:
    return {
        "limit": settings.LOGIN_RATE_LIMIT_ATTEMPTS,
        "window": settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS,
        "lockout": settings.LOGIN_RATE_LIMIT_LOCKOUT_SECONDS,
    }
