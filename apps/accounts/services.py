"""Account-related service functions (activation, audit-safe helpers)."""
from __future__ import annotations

from django.utils import timezone

from apps.activity_logs.models import ActivityLog
from apps.activity_logs.services import log_activity


def set_student_active(student, active: bool, actor) -> None:
    """Activate or deactivate a student and kill any live playback sessions."""
    student.is_active = active
    student.save(update_fields=["is_active"])

    if not active:
        from apps.streaming.services import revoke_user_sessions

        revoke_user_sessions(student, reason="account_deactivated")

    log_activity(
        actor,
        ActivityLog.Type.STUDENT_ACTIVATED if active else ActivityLog.Type.STUDENT_DEACTIVATED,
        metadata={"student_id": student.pk, "student_username": student.username},
        content_title="",
    )


def active_share_counts_for_students():
    """Utility queryset annotation helper kept here to avoid circular imports."""
    from django.db.models import Count, Q

    from apps.sharing.models import ContentShare

    return ContentShare.objects.filter(
        is_active=True,
        student__role="student",
        student__is_active=True,
        content__status="published",
        content__topic__status="active",
    ).values("student_id").annotate(total=Count("id"))


def now():
    return timezone.now()
