"""Auth signals: audit login/logout and enforce role consistency."""
from __future__ import annotations

import logging

from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from apps.common.utils import client_ip

logger = logging.getLogger("apps.accounts")

ROLE_ADMIN = "admin"


def _request_meta(request):
    if request is None:
        return {}
    return {"ip": client_ip(request), "user_agent": (request.META.get("HTTP_USER_AGENT") or "")[:180]}


@receiver(user_logged_in)
def log_successful_login(sender, request, user, **kwargs):
    try:
        from apps.activity_logs.models import ActivityLog
        from apps.activity_logs.services import log_activity

        log_activity(
            user,
            ActivityLog.Type.LOGIN,
            metadata=_request_meta(request) | {"role": user.role},
        )
    except Exception:  # pragma: no cover - logging must never block login
        logger.exception("Unable to record login activity")


@receiver(user_logged_out)
def log_logout(sender, request, user, **kwargs):
    if not user:
        return
    try:
        from apps.activity_logs.models import ActivityLog
        from apps.activity_logs.services import log_activity

        log_activity(user, ActivityLog.Type.LOGOUT, metadata=_request_meta(request))
    except Exception:  # pragma: no cover
        logger.exception("Unable to record logout activity")


@receiver(user_login_failed)
def log_failed_login(sender, credentials, request=None, **kwargs):
    """Record only the attempted identifier, never the password."""
    try:
        from apps.activity_logs.models import ActivityLog
        from apps.activity_logs.services import log_activity

        identifier = (credentials or {}).get("username", "")
        log_activity(
            None,
            ActivityLog.Type.LOGIN_FAILED,
            metadata=_request_meta(request) | {"identifier": str(identifier)[:150]},
        )
    except Exception:  # pragma: no cover
        logger.exception("Unable to record failed login activity")
