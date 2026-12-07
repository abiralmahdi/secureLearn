"""Shared helpers for the project's automated tests.

These are plain functions rather than fixtures so they stay usable from any
Django ``TestCase`` without extra dependencies.
"""
from __future__ import annotations

import atexit
import shutil
import tempfile
import uuid
from pathlib import Path

from django.core.files.storage import default_storage, storages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils.functional import empty

from apps.accounts.models import User
from apps.contents.models import Content, ContentFile
from apps.sharing.models import ContentShare
from apps.topics.models import Topic

DEFAULT_PASSWORD = "Str0ngPass!2345"

# One temp directory for the whole test run keeps Django's cached storage
# location stable across test classes. It is removed when the process exits.
TEST_MEDIA_ROOT = Path(tempfile.mkdtemp(prefix="securelearn-test-media-"))
atexit.register(shutil.rmtree, TEST_MEDIA_ROOT, ignore_errors=True)

PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
VIDEO_BYTES = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"


class MediaIsolationMixin:
    """Point MEDIA_ROOT/HLS_ROOT at the disposable test directory."""

    @classmethod
    def setUpClass(cls):
        cls._media_override = override_settings(
            MEDIA_ROOT=TEST_MEDIA_ROOT,
            HLS_ROOT=TEST_MEDIA_ROOT / "hls",
        )
        cls._media_override.enable()
        # The default storage is a lazy wrapper; drop any instance created with
        # the real MEDIA_ROOT before the override was applied.
        default_storage._wrapped = empty
        storages._backends = None
        storages._storages = {}
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._media_override.disable()


def make_user(
    username: str | None = None,
    *,
    role: str = User.Role.STUDENT,
    password: str = DEFAULT_PASSWORD,
    **kwargs,
) -> User:
    username = username or f"user_{uuid.uuid4().hex[:8]}"
    user = User(
        username=username,
        email=kwargs.pop("email", f"{username}@example.com"),
        full_name=kwargs.pop("full_name", f"Test {username.title()}"),
        role=role,
        **kwargs,
    )
    user.set_password(password)
    user.save()
    return user


def make_admin(username: str | None = None, **kwargs) -> User:
    return make_user(username or f"admin_{uuid.uuid4().hex[:8]}", role=User.Role.ADMIN, **kwargs)


def make_superuser(username: str | None = None, **kwargs) -> User:
    return make_user(
        username or f"super_{uuid.uuid4().hex[:8]}",
        role=User.Role.ADMIN,
        is_staff=True,
        is_superuser=True,
        **kwargs,
    )


def make_topic(name: str | None = None, *, status: str = Topic.Status.ACTIVE, **kwargs) -> Topic:
    return Topic.objects.create(
        name=name or f"Topic {uuid.uuid4().hex[:8]}",
        status=status,
        **kwargs,
    )


def make_content(
    topic: Topic,
    *,
    title: str | None = None,
    status: str = Content.Status.PUBLISHED,
    created_by: User | None = None,
    **kwargs,
) -> Content:
    return Content.objects.create(
        topic=topic,
        title=title or f"Content {uuid.uuid4().hex[:8]}",
        status=status,
        created_by=created_by,
        **kwargs,
    )


def make_share(content: Content, student: User, *, shared_by: User | None = None) -> ContentShare:
    return ContentShare.objects.create(
        content=content,
        student=student,
        shared_by=shared_by,
    )


def make_file(
    content: Content,
    file_type: str,
    *,
    filename: str | None = None,
    body: bytes | None = None,
    hls_status: str | None = None,
    **kwargs,
) -> ContentFile:
    if body is None:
        body = PDF_BYTES if file_type == ContentFile.FileType.PDF else VIDEO_BYTES
    filename = filename or (
        f"document-{uuid.uuid4().hex[:6]}.pdf"
        if file_type == ContentFile.FileType.PDF
        else f"video-{uuid.uuid4().hex[:6]}.mp4"
    )
    upload = SimpleUploadedFile(
        filename,
        body,
        content_type="application/pdf"
        if file_type == ContentFile.FileType.PDF
        else "video/mp4",
    )
    if hls_status is None:
        hls_status = (
            ContentFile.HlsStatus.NOT_REQUIRED
            if file_type == ContentFile.FileType.PDF
            else ContentFile.HlsStatus.READY
        )
    return ContentFile.objects.create(
        content=content,
        file=upload,
        file_type=file_type,
        original_filename=filename,
        size_bytes=len(body),
        mime_type="application/pdf"
        if file_type == ContentFile.FileType.PDF
        else "video/mp4",
        hls_status=hls_status,
        **kwargs,
    )


def make_video(content: Content, **kwargs) -> ContentFile:
    return make_file(content, ContentFile.FileType.VIDEO, **kwargs)


def make_pdf(content: Content, **kwargs) -> ContentFile:
    return make_file(content, ContentFile.FileType.PDF, **kwargs)
