"""Upload validation: extension allow-list, magic-byte sniffing and size caps.

Browser-provided Content-Type is not trusted. The first bytes of every upload are
inspected so renaming a ZIP to .pdf does not pass validation.
"""
from __future__ import annotations

import mimetypes
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError

from apps.common.utils import truncate_filename

from .models import ContentFile


@dataclass(frozen=True)
class UploadInfo:
    file_type: str
    extension: str
    size: int
    original_filename: str
    mime_type: str


def _max_bytes(file_type: str) -> int:
    if file_type == ContentFile.FileType.VIDEO:
        return settings.MAX_VIDEO_UPLOAD_MB * 1024 * 1024
    return settings.MAX_PDF_UPLOAD_MB * 1024 * 1024


def _sniff(header: bytes) -> str | None:
    if header.startswith(b"%PDF-"):
        return ContentFile.FileType.PDF
    # ISO Base Media (MP4 / MOV / M4V) stores 'ftyp' at offset 4.
    if len(header) >= 12 and header[4:8] == b"ftyp":
        return ContentFile.FileType.VIDEO
    # Matroska / WebM EBML header.
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return ContentFile.FileType.VIDEO
    return None


def validate_uploaded_file(upload) -> UploadInfo:
    if upload is None:
        raise ValidationError("No file was supplied.")

    original = truncate_filename(Path(upload.name).name)
    extension = Path(original).suffix.lower().lstrip(".")
    size = int(getattr(upload, "size", 0) or 0)
    if size <= 0:
        raise ValidationError("The uploaded file is empty.")

    if extension in settings.PDF_ALLOWED_EXTENSIONS:
        declared_type = ContentFile.FileType.PDF
    elif extension in settings.VIDEO_ALLOWED_EXTENSIONS:
        declared_type = ContentFile.FileType.VIDEO
    else:
        raise ValidationError(
            "Unsupported file type. Upload a video (MP4, M4V, MOV, WebM, MKV) "
            "or a PDF document."
        )

    if size > _max_bytes(declared_type):
        limit = _max_bytes(declared_type) // (1024 * 1024)
        raise ValidationError(f"File is too large. The limit is {limit} MB.")

    try:
        upload.seek(0)
        header = upload.read(64)
    finally:
        upload.seek(0)

    detected_type = _sniff(header)
    if detected_type != declared_type:
        raise ValidationError(
            "The file contents do not match its extension. Upload a genuine "
            f"{'PDF' if declared_type == ContentFile.FileType.PDF else 'video'} file."
        )

    mime_type = mimetypes.guess_type(f"x.{extension}")[0] or "application/octet-stream"
    if declared_type == ContentFile.FileType.PDF:
        mime_type = "application/pdf"
    elif mime_type.startswith("video/"):
        pass
    else:
        mime_type = "video/mp4"

    return UploadInfo(
        file_type=declared_type,
        extension=extension,
        size=size,
        original_filename=original,
        mime_type=mime_type,
    )


def validate_thumbnail(upload) -> None:
    if upload is None:
        return
    name = getattr(upload, "name", "")
    extension = Path(name).suffix.lower().lstrip(".")
    if extension not in settings.THUMBNAIL_ALLOWED_EXTENSIONS:
        raise ValidationError("Thumbnail must be a JPG, PNG or WebP image.")
    if int(getattr(upload, "size", 0) or 0) > settings.MAX_IMAGE_UPLOAD_MB * 1024 * 1024:
        raise ValidationError(
            f"Thumbnail must be {settings.MAX_IMAGE_UPLOAD_MB} MB or smaller."
        )
