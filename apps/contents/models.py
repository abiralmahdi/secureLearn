import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.urls import reverse


def content_thumbnail_upload_to(instance, filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        ext = ".img"
    return f"content_thumbnails/{uuid.uuid4().hex}{ext}"


def content_file_upload_to(instance, filename: str) -> str:
    """Generate an opaque, non-guessable path for a private original file.

    The original filename is never used on disk. This avoids collisions and
    prevents path traversal or enumeration via filenames.
    """
    ext = Path(filename).suffix.lower()
    if len(ext) > 12 or not ext.startswith("."):
        ext = ""
    content_id = instance.content_id or "unassigned"
    return f"content_files/{content_id}/{uuid.uuid4().hex}{ext}"


class Content(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    topic = models.ForeignKey(
        "topics.Topic", on_delete=models.PROTECT, related_name="contents"
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    thumbnail = models.ImageField(
        upload_to=content_thumbnail_upload_to, blank=True, null=True
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_contents",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["topic", "status"]),
        ]
        verbose_name = "Content item"
        verbose_name_plural = "Content items"

    def __str__(self) -> str:
        return self.title

    @property
    def is_published(self) -> bool:
        return self.status == self.Status.PUBLISHED and self.topic.is_active

    def get_absolute_url(self):
        return reverse("contents_admin:detail", kwargs={"pk": self.pk})

    @property
    def video_count(self) -> int:
        return self.files.filter(file_type=ContentFile.FileType.VIDEO).count()

    @property
    def pdf_count(self) -> int:
        return self.files.filter(file_type=ContentFile.FileType.PDF).count()


class ContentFile(models.Model):
    class FileType(models.TextChoices):
        VIDEO = "video", "Video"
        PDF = "pdf", "PDF document"

    class HlsStatus(models.TextChoices):
        NOT_REQUIRED = "not_required", "Not required"
        PENDING = "pending", "Queued"
        PROCESSING = "processing", "Processing"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    content = models.ForeignKey(Content, on_delete=models.CASCADE, related_name="files")
    file = models.FileField(upload_to=content_file_upload_to, max_length=255)
    file_type = models.CharField(max_length=10, choices=FileType.choices)
    original_filename = models.CharField(max_length=255)
    size_bytes = models.BigIntegerField(default=0)
    mime_type = models.CharField(max_length=100, blank=True)
    duration_seconds = models.FloatField(null=True, blank=True)
    display_order = models.PositiveIntegerField(default=0)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    hls_status = models.CharField(
        max_length=20, choices=HlsStatus.choices, default=HlsStatus.NOT_REQUIRED
    )
    hls_error = models.TextField(blank=True)
    hls_started_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["display_order", "id"]
        indexes = [
            models.Index(fields=["content", "display_order"]),
            models.Index(fields=["file_type", "hls_status"]),
        ]
        verbose_name = "Content file"
        verbose_name_plural = "Content files"

    def __str__(self) -> str:
        return f"{self.original_filename} ({self.get_file_type_display()})"

    @property
    def is_video(self) -> bool:
        return self.file_type == self.FileType.VIDEO

    @property
    def is_pdf(self) -> bool:
        return self.file_type == self.FileType.PDF

    @property
    def hls_ready(self) -> bool:
        return self.hls_status == self.HlsStatus.READY

    @property
    def hls_pending(self) -> bool:
        return self.hls_status in {self.HlsStatus.PENDING, self.HlsStatus.PROCESSING}

    @property
    def safe_filename(self) -> str:
        return self.original_filename or "file"
