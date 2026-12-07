"""Grant/revoke services. All permission mutations pass through here."""
from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.activity_logs.models import ActivityLog
from apps.activity_logs.services import log_activity

from .models import ContentShare


@transaction.atomic
def share_content(content, students, actor) -> tuple[int, int]:
    """Share content with active students.

    Returns (newly_granted, already_shared). Existing revoked grants are
    reactivated in place, preserving the unique (content, student) row.
    """
    granted = 0
    already = 0
    now = timezone.now()

    for student in students:
        if student.role != "student" or not student.is_active:
            continue
        share = ContentShare.objects.filter(content=content, student=student).first()
        if share and share.is_active:
            already += 1
            continue
        if share:
            share.is_active = True
            share.shared_by = actor
            share.shared_at = now
            share.revoked_at = None
            share.revoked_by = None
            share.save(
                update_fields=[
                    "is_active",
                    "shared_by",
                    "shared_at",
                    "revoked_at",
                    "revoked_by",
                ]
            )
        else:
            share = ContentShare.objects.create(
                content=content,
                student=student,
                shared_by=actor,
                shared_at=now,
            )
        granted += 1
        log_activity(
            actor,
            ActivityLog.Type.SHARE_GRANT,
            content=content,
            metadata={
                "student_id": student.pk,
                "student_username": student.username,
                "share_id": share.pk,
            },
        )

    return granted, already


@transaction.atomic
def revoke_share(share: ContentShare, actor) -> bool:
    if not share.is_active:
        return False

    share.is_active = False
    share.revoked_at = timezone.now()
    share.revoked_by = actor
    share.save(update_fields=["is_active", "revoked_at", "revoked_by"])

    # Immediately kill playback sessions tied to this grant. Media endpoints
    # re-check the share on every request, so this is belt-and-braces.
    from apps.streaming.services import revoke_share_sessions

    revoke_share_sessions(share)

    log_activity(
        actor,
        ActivityLog.Type.SHARE_REVOKE,
        content=share.content,
        metadata={
            "student_id": share.student_id,
            "student_username": share.student.username,
            "share_id": share.pk,
        },
    )
    return True


@transaction.atomic
def revoke_shares(content, student_ids, actor) -> int:
    revoked = 0
    shares = ContentShare.objects.filter(
        content=content, student_id__in=student_ids, is_active=True
    ).select_related("student", "content")
    for share in shares:
        if revoke_share(share, actor):
            revoked += 1
    return revoked
