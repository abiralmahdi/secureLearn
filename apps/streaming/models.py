import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class PlaybackSession(models.Model):
    """Server-side record backing a short-lived playback token.

    Revoking a share (or deactivating an account) marks these rows revoked, so
    existing tokens stop working immediately even before their signed expiry.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="playback_sessions",
    )
    content_file = models.ForeignKey(
        "contents.ContentFile",
        on_delete=models.CASCADE,
        related_name="playback_sessions",
    )
    share = models.ForeignKey(
        "sharing.ContentShare",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="playback_sessions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "expires_at"]),
            models.Index(fields=["content_file", "user"]),
            models.Index(fields=["revoked_at"]),
        ]
        verbose_name = "Playback session"

    def __str__(self) -> str:
        return f"{self.user} · {self.content_file.original_filename} · {self.created_at:%Y-%m-%d %H:%M}"

    @property
    def is_live(self) -> bool:
        return self.revoked_at is None and self.expires_at > timezone.now()
