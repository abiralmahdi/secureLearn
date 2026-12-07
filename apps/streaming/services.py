"""Playback session lifecycle and token validation."""
from __future__ import annotations

from django.conf import settings
from django.utils import timezone

from apps.accounts.permissions import is_admin
from apps.activity_logs.models import ActivityLog
from apps.activity_logs.services import log_activity
from apps.contents.models import ContentFile
from apps.contents.permissions import active_share_for, can_access_file
from apps.sharing.models import ContentShare

from .models import PlaybackSession
from .tokens import PURPOSE_PDF, PURPOSE_STREAM, load_token


class PlaybackAuthorizationError(Exception):
    """Raised when a token or underlying permission is invalid."""


def create_playback_session(user, content_file, share) -> PlaybackSession:
    now = timezone.now()
    idle_cutoff = now - timezone.timedelta(seconds=settings.PLAYBACK_SESSION_IDLE_SECONDS)

    # One live session per file per user keeps reloads from tripping the limit.
    PlaybackSession.objects.filter(
        user=user,
        content_file=content_file,
        revoked_at__isnull=True,
    ).update(revoked_at=now, revoked_reason="replaced")

    if not is_admin(user):
        live = PlaybackSession.objects.filter(
            user=user,
            revoked_at__isnull=True,
            expires_at__gt=now,
            last_seen__gte=idle_cutoff,
        )
        live_count = live.count()
        excess = live_count - settings.MAX_CONCURRENT_STREAMS + 1
        if excess > 0:
            for stale in live.order_by("last_seen")[:excess]:
                PlaybackSession.objects.filter(pk=stale.pk).update(
                    revoked_at=now, revoked_reason="concurrency_limit"
                )

    session = PlaybackSession.objects.create(
        user=user,
        content_file=content_file,
        share=share,
        expires_at=now + timezone.timedelta(seconds=settings.STREAM_TOKEN_TTL),
    )

    if not is_admin(user):
        log_activity(
            user,
            ActivityLog.Type.VIDEO_PLAY,
            content=content_file.content,
            metadata={
                "file_id": str(content_file.uuid),
                "filename": content_file.original_filename,
                "session_id": str(session.pk),
            },
        )
    return session


def require_valid_token(request, content_file: ContentFile, token: str | None, purpose: str):
    """Validate a signed token and the live authorization state.

    Returns (payload, session|None). Raises PlaybackAuthorizationError on any
    mismatch so callers can return 403 without leaking details.
    """
    payload = load_token(token, purpose)
    if not payload:
        raise PlaybackAuthorizationError("invalid_or_expired_token")

    if payload.get("u") != request.user.pk:
        raise PlaybackAuthorizationError("user_mismatch")
    if payload.get("f") != str(content_file.uuid):
        raise PlaybackAuthorizationError("file_mismatch")
    if payload.get("c") != content_file.content_id:
        raise PlaybackAuthorizationError("content_mismatch")

    if not can_access_file(request.user, content_file):
        raise PlaybackAuthorizationError("permission_denied")

    session = None
    if purpose == PURPOSE_STREAM:
        session_id = payload.get("sid")
        if not session_id:
            raise PlaybackAuthorizationError("missing_session")
        session = PlaybackSession.objects.select_related("content_file").filter(
            pk=session_id, user=request.user, content_file=content_file
        ).first()
        if not session or session.revoked_at is not None:
            raise PlaybackAuthorizationError("session_revoked")
        if session.expires_at <= timezone.now():
            raise PlaybackAuthorizationError("session_expired")

        if not is_admin(request.user):
            share = active_share_for(request.user, content_file.content)
            if not share or session.share_id != share.pk:
                raise PlaybackAuthorizationError("share_revoked")

        # Throttle writes: refresh last_seen at most every few minutes.
        now = timezone.now()
        if session.last_seen < now - timezone.timedelta(minutes=5):
            PlaybackSession.objects.filter(pk=session.pk).update(last_seen=now)
            session.last_seen = now
    elif purpose != PURPOSE_PDF:
        raise PlaybackAuthorizationError("bad_purpose")

    return payload, session


def ensure_pdf_access(request, content_file):
    if not can_access_file(request.user, content_file):
        raise PlaybackAuthorizationError("permission_denied")
    if not is_admin(request.user):
        share = active_share_for(request.user, content_file.content)
        if not share:
            raise PlaybackAuthorizationError("share_revoked")


def revoke_share_sessions(share: ContentShare) -> int:
    now = timezone.now()
    return PlaybackSession.objects.filter(
        user=share.student,
        content_file__content=share.content,
        revoked_at__isnull=True,
    ).update(revoked_at=now, revoked_reason="share_revoked")


def revoke_user_sessions(user, reason: str = "account_disabled") -> int:
    now = timezone.now()
    return PlaybackSession.objects.filter(
        user=user, revoked_at__isnull=True
    ).update(revoked_at=now, revoked_reason=reason[:60])


def end_session(session: PlaybackSession) -> None:
    if session.revoked_at is None:
        PlaybackSession.objects.filter(pk=session.pk).update(
            revoked_at=timezone.now(), revoked_reason="client_ended"
        )
