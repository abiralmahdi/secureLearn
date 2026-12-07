import uuid
from pathlib import Path

from django.db import models
from django.urls import reverse


def topic_thumbnail_upload_to(instance, filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        ext = ".img"
    return f"topic_thumbnails/{uuid.uuid4().hex}{ext}"


class Topic(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    thumbnail = models.ImageField(
        upload_to=topic_thumbnail_upload_to, blank=True, null=True
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["status", "name"])]
        verbose_name = "Topic / Subject"

    def __str__(self) -> str:
        return self.name

    @property
    def is_active(self) -> bool:
        return self.status == self.Status.ACTIVE

    def get_absolute_url(self):
        return reverse("topics:list")


class TopicThumbnailBase:
    """Marker kept for clarity; thumbnail access is guarded in views."""
