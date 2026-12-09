from django.conf import settings
from django.db import models


class ActivityLog(models.Model):
    """Minimal audit trail for security-relevant events.

    No IP geolocation, keystroke tracking, or player telemetry is recorded. Each
    row captures who did what, to which content, and when.
    """

    class Type(models.TextChoices):
        LOGIN = "login", "Login"
        LOGOUT = "logout", "Logout"
        LOGIN_FAILED = "login_failed", "Failed login"
        REGISTER = "register", "Registration"
        PROFILE_UPDATE = "profile_update", "Profile updated"
        PASSWORD_CHANGE = "password_change", "Password changed"

        CONTENT_VIEW = "content_view", "Content opened"
        VIDEO_PLAY = "video_play", "Video playback started"
        PDF_VIEW = "pdf_view", "PDF opened"

        SHARE_GRANT = "share_grant", "Content shared"
        SHARE_REVOKE = "share_revoke", "Share revoked"

        CONTENT_CREATE = "content_create", "Content created"
        CONTENT_UPDATE = "content_update", "Content updated"
        CONTENT_ARCHIVE = "content_archive", "Content archived"
        CONTENT_DELETE = "content_delete", "Content deleted"
        FILE_UPLOAD = "file_upload", "File uploaded"
        FILE_REPLACE = "file_replace", "File replaced"
        FILE_DELETE = "file_delete", "File deleted"

        TOPIC_CREATE = "topic_create", "Topic created"
        TOPIC_UPDATE = "topic_update", "Topic updated"
        TOPIC_DELETE = "topic_delete", "Topic deleted"

        STUDENT_ACTIVATED = "student_activated", "User activated"
        STUDENT_DEACTIVATED = "student_deactivated", "User deactivated"
        ADMIN_USER_UPDATE = "admin_user_update", "User details changed"
        ADMIN_PASSWORD_RESET = "admin_password_reset", "Password reset by administrator"

        MASKED_LINK_CREATE = "masked_link_create", "Secure link created"
        MASKED_LINK_REVOKE = "masked_link_revoke", "Secure link revoked"
        MASKED_LINK_OPEN = "masked_link_open", "Secure link opened"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activity_logs",
    )
    content = models.ForeignKey(
        "contents.Content",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activity_logs",
    )
    content_title = models.CharField(max_length=255, blank=True)
    activity_type = models.CharField(max_length=40, choices=Type.choices)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["user", "activity_type"]),
            models.Index(fields=["content", "activity_type"]),
            models.Index(fields=["activity_type", "timestamp"]),
        ]
        verbose_name = "Activity log entry"
        verbose_name_plural = "Activity logs"

    def __str__(self) -> str:
        actor = self.user.display_name if self.user else "Anonymous"
        return f"{actor} · {self.get_activity_type_display()} · {self.timestamp:%Y-%m-%d %H:%M}"
