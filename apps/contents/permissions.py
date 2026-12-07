"""Single source of truth for content authorization.

Templates may hide links, but every privileged view and media endpoint calls
these helpers. Frontend visibility is never treated as authorization.
"""
from __future__ import annotations

from django.db.models import QuerySet

from apps.accounts.permissions import is_admin, is_student

from .models import Content, ContentFile


def active_share_for(user, content):
    if not is_student(user):
        return None
    return content.shares.filter(student=user, is_active=True).first()


def is_visible_to_students(content: Content) -> bool:
    return (
        content.status == Content.Status.PUBLISHED
        and content.topic.status == content.topic.Status.ACTIVE
    )


def can_access_content(user, content: Content) -> bool:
    if is_admin(user):
        return True
    if not is_student(user):
        return False
    if not is_visible_to_students(content):
        return False
    return content.shares.filter(student=user, is_active=True).exists()


def can_access_file(user, content_file: ContentFile) -> bool:
    return can_access_content(user, content_file.content)


def accessible_contents(user) -> QuerySet[Content]:
    """Published, active-topic content explicitly shared with this student."""
    if not is_student(user):
        return Content.objects.none()
    return (
        Content.objects.filter(
            status=Content.Status.PUBLISHED,
            topic__status="active",
            shares__student=user,
            shares__is_active=True,
        )
        .select_related("topic")
        .distinct()
    )
