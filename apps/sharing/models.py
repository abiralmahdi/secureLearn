from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class ContentShare(models.Model):
    """Explicit, revocable grant of one content item to one student."""

    content = models.ForeignKey(
        "contents.Content", on_delete=models.CASCADE, related_name="shares"
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="content_shares",
        limit_choices_to={"role": "student"},
    )
    shared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="shares_granted",
    )
    shared_at = models.DateTimeField(default=timezone.now)
    is_active = models.BooleanField(default=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="shares_revoked",
    )

    class Meta:
        ordering = ["-shared_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["content", "student"], name="uniq_content_student_share"
            )
        ]
        indexes = [
            models.Index(fields=["student", "is_active"]),
            models.Index(fields=["content", "is_active"]),
            models.Index(fields=["shared_at"]),
        ]

    def __str__(self) -> str:
        state = "active" if self.is_active else "revoked"
        return f"{self.content} → {self.student.display_name} ({state})"

    def clean(self):
        if self.student_id and getattr(self.student, "role", None) != "student":
            raise ValidationError("Content can only be shared with students.")

    @property
    def is_currently_active(self) -> bool:
        return self.is_active and self.content.status == "published"
