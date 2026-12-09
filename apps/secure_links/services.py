from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.activity_logs.models import ActivityLog
from apps.activity_logs.services import log_activity

from .models import MaskedLink, MaskedLinkAccess


@transaction.atomic
def add_users_to_link(link: MaskedLink, users, actor) -> int:
    """Grant a masked link to active users. Existing grants are left alone."""
    created = 0
    for user in users:
        if getattr(user, "role", None) != "student" or not user.is_active:
            continue
        _, was_created = MaskedLinkAccess.objects.get_or_create(
            link=link,
            user=user,
            defaults={"granted_by": actor},
        )
        if was_created:
            created += 1
    return created


@transaction.atomic
def create_masked_link(
    *,
    title: str,
    destination_url: str,
    expires_at,
    users,
    actor,
    notes: str = "",
    single_use: bool = True,
) -> tuple[MaskedLink, int]:
    link = MaskedLink.objects.create(
        title=title.strip(),
        destination_url=destination_url.strip(),
        expires_at=expires_at,
        notes=notes.strip(),
        single_use=single_use,
        created_by=actor,
    )
    granted = add_users_to_link(link, users, actor)
    log_activity(
        actor,
        ActivityLog.Type.MASKED_LINK_CREATE,
        metadata={
            "link_id": link.pk,
            "link_title": link.title,
            "granted": granted,
        },
    )
    return link, granted


@transaction.atomic
def revoke_masked_link(link: MaskedLink, actor) -> bool:
    if not link.is_active:
        return False
    link.is_active = False
    link.revoked_at = timezone.now()
    link.revoked_by = actor
    link.save(update_fields=["is_active", "revoked_at", "revoked_by"])
    log_activity(
        actor,
        ActivityLog.Type.MASKED_LINK_REVOKE,
        metadata={"link_id": link.pk, "link_title": link.title},
    )
    return True


@transaction.atomic
def reactivate_masked_link(link: MaskedLink, actor, *, expires_at=None) -> bool:
    """Re-enable a revoked link, optionally with a fresh expiry."""
    if expires_at is not None:
        link.expires_at = expires_at
    if link.is_expired:
        return False
    if link.is_active:
        return False
    link.is_active = True
    link.revoked_at = None
    link.revoked_by = None
    link.save(update_fields=["is_active", "expires_at", "revoked_at", "revoked_by"])
    log_activity(
        actor,
        ActivityLog.Type.MASKED_LINK_CREATE,
        metadata={"link_id": link.pk, "link_title": link.title, "reactivated": True},
    )
    return True


@transaction.atomic
def consume_masked_link(link_id: int, user, request=None):
    """Atomically spend a user's access to a masked link.

    Single-use links reject a second open with ``used``. Reusable links may be
    opened repeatedly until they expire. Returns ``(destination_url, reason)``;
    ``reason`` is ``ok`` on success and one of ``not_granted``, ``revoked``,
    ``expired`` or ``used`` otherwise.
    """
    link = MaskedLink.objects.select_for_update().get(pk=link_id)
    access = (
        MaskedLinkAccess.objects.select_for_update()
        .filter(link=link, user=user)
        .first()
    )
    if access is None:
        return None, "not_granted"
    if not link.is_active:
        return None, "revoked"
    if link.expires_at <= timezone.now():
        return None, "expired"
    if link.single_use and access.used_at is not None:
        return None, "used"

    now = timezone.now()
    if access.used_at is None:
        access.used_at = now
    access.last_opened_at = now
    access.open_count += 1
    access.save(update_fields=["used_at", "last_opened_at", "open_count"])
    log_activity(
        user,
        ActivityLog.Type.MASKED_LINK_OPEN,
        request=request,
        metadata={
            "link_id": link.pk,
            "link_title": link.title,
            "open_count": access.open_count,
        },
    )
    return link.destination_url, "ok"
