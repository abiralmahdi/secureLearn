"""Masked, expiring links to external destinations (any web link).

Only the masked ``/s/<token>/`` URL is ever rendered to an end user. The real
destination is stored server-side and is released through a single redirect
after the link, the signed-in user, the grant and the expiry have all been
checked.
"""
from __future__ import annotations

import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from .validators import validate_redirect_url


def generate_link_token() -> str:
    """Return an unguessable URL-safe token for a masked link."""
    return secrets.token_urlsafe(32)


class MaskedLink(models.Model):
    token = models.CharField(
        max_length=64,
        unique=True,
        default=generate_link_token,
        editable=False,
        db_index=True,
    )
    title = models.CharField(max_length=200)
    destination_url = models.URLField(
        max_length=2048,
        help_text="The real destination URL. It is stored server-side and never rendered.",
    )
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="masked_links_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    single_use = models.BooleanField(
        default=True,
        help_text=(
            "When checked, each recipient can open the link once. Uncheck to "
            "allow repeated access until it expires."
        ),
    )
    is_active = models.BooleanField(default=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="masked_links_revoked",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["expires_at", "is_active"]),
            models.Index(fields=["created_at"]),
        ]
        verbose_name = "Secure link"
        verbose_name_plural = "Secure links"

    def __str__(self) -> str:
        return f"{self.title} ({self.status_label})"

    @property
    def is_expired(self) -> bool:
        return self.expires_at <= timezone.now()

    @property
    def is_available(self) -> bool:
        return self.is_active and not self.is_expired

    @property
    def status_label(self) -> str:
        if not self.is_active:
            return "Revoked"
        if self.is_expired:
            return "Expired"
        return "Active"

    def clean(self):
        if self.destination_url:
            self.destination_url = self.destination_url.strip()
            validate_redirect_url(self.destination_url)


class MaskedLinkAccess(models.Model):
    """One user's one-time grant for a masked link."""

    link = models.ForeignKey(
        MaskedLink, on_delete=models.CASCADE, related_name="accesses"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="masked_link_accesses",
        limit_choices_to={"role": "student"},
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="masked_link_accesses_granted",
    )
    granted_at = models.DateTimeField(auto_now_add=True)
    used_at = models.DateTimeField(null=True, blank=True)
    open_count = models.PositiveIntegerField(default=0)
    last_opened_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["link", "user__full_name", "user__username"]
        constraints = [
            models.UniqueConstraint(
                fields=["link", "user"], name="uniq_masked_link_user_access"
            )
        ]
        indexes = [
            models.Index(fields=["user", "used_at"]),
            models.Index(fields=["link", "used_at"]),
        ]
        verbose_name = "Secure link access"
        verbose_name_plural = "Secure link accesses"

    def __str__(self) -> str:
        state = "used" if self.used_at else "unused"
        return f"{self.link.title} → {self.user.display_name} ({state})"

    def clean(self):
        if self.user_id and getattr(self.user, "role", None) != "student":
            raise ValidationError("Secure links can only be shared with users.")

    @property
    def status(self) -> str:
        if self.used_at and self.link.single_use:
            return "used"
        if not self.link.is_active:
            return "revoked"
        if self.link.is_expired:
            return "expired"
        return "available"

    @property
    def status_label(self) -> str:
        return {
            "used": "Opened",
            "revoked": "Revoked",
            "expired": "Expired",
            "available": "Available",
        }.get(self.status, self.status.title())
