"""Write-only audit helper used across apps."""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from apps.common.utils import client_ip

from .models import ActivityLog


def _json_safe(value: Any):
    if isinstance(value, dict):
        return {str(key): _json_safe(val) for key, val in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (uuid.UUID,)):
        return str(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def log_activity(
    user,
    activity_type: str,
    *,
    content=None,
    request=None,
    metadata: dict | None = None,
    content_title: str | None = None,
) -> ActivityLog:
    if content is not None and content_title is None:
        content_title = content.title
    return ActivityLog.objects.create(
        user=user if getattr(user, "pk", None) else None,
        content=content,
        content_title=(content_title or "")[:255],
        activity_type=activity_type,
        metadata=_json_safe(metadata or {}),
        ip_address=client_ip(request),
    )
