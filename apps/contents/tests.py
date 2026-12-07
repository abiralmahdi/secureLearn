from __future__ import annotations

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.common.testing import (
    PDF_BYTES,
    VIDEO_BYTES,
    MediaIsolationMixin,
    make_admin,
    make_content,
    make_pdf,
    make_share,
    make_topic,
    make_user,
    make_video,
)
from apps.contents.models import Content
from apps.contents.services import (
    add_files_to_content,
    delete_content_file,
    move_content_file,
    replace_content_file,
)
from apps.contents.validators import validate_uploaded_file
from apps.topics.models import Topic


class UploadValidationTests(TestCase):
    def test_valid_pdf_is_accepted(self):
        info = validate_uploaded_file(SimpleUploadedFile("notes.pdf", PDF_BYTES))
        self.assertEqual(info.file_type, "pdf")
        self.assertEqual(info.mime_type, "application/pdf")

    def test_valid_mp4_is_accepted(self):
        info = validate_uploaded_file(SimpleUploadedFile("clip.mp4", VIDEO_BYTES))
        self.assertEqual(info.file_type, "video")

    def test_renamed_zip_is_rejected(self):
        upload = SimpleUploadedFile("fake.pdf", b"PK\x03\x04 not really a pdf")
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload)

    def test_video_extension_with_pdf_contents_is_rejected(self):
        upload = SimpleUploadedFile("fake.mp4", PDF_BYTES)
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload)

    def test_unsupported_extension_is_rejected(self):
        upload = SimpleUploadedFile("notes.exe", b"MZ\x90\x00")
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload)

    def test_empty_file_is_rejected(self):
        upload = SimpleUploadedFile("empty.pdf", b"")
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload)

    @override_settings(MAX_PDF_UPLOAD_MB=0)
    def test_oversized_pdf_is_rejected(self):
        upload = SimpleUploadedFile("big.pdf", PDF_BYTES)
        with self.assertRaises(ValidationError):
            validate_uploaded_file(upload)


class ContentVisibilityTests(MediaIsolationMixin, TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.student = make_user(username="student_a")
        self.other_student = make_user(username="student_b")
        self.topic = make_topic("Networking")
        self.content = make_content(self.topic, title="Shared material")
        make_share(self.content, self.student)

    def test_shared_published_content_is_visible(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("student:content_detail", args=[self.content.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Shared material")

    def test_unshared_content_returns_404(self):
        self.client.force_login(self.other_student)
        response = self.client.get(reverse("student:content_detail", args=[self.content.pk]))
        self.assertEqual(response.status_code, 404)

    def test_draft_content_returns_404_even_when_shared(self):
        draft = make_content(self.topic, title="Draft", status=Content.Status.DRAFT)
        make_share(draft, self.student)
        self.client.force_login(self.student)
        response = self.client.get(reverse("student:content_detail", args=[draft.pk]))
        self.assertEqual(response.status_code, 404)

    def test_archived_content_returns_404_even_when_shared(self):
        archived = make_content(self.topic, title="Old", status=Content.Status.ARCHIVED)
        make_share(archived, self.student)
        self.client.force_login(self.student)
        response = self.client.get(reverse("student:content_detail", args=[archived.pk]))
        self.assertEqual(response.status_code, 404)

    def test_inactive_topic_hides_content(self):
        self.topic.status = Topic.Status.INACTIVE
        self.topic.save(update_fields=["status"])
        self.client.force_login(self.student)
        response = self.client.get(reverse("student:content_detail", args=[self.content.pk]))
        self.assertEqual(response.status_code, 404)

    def test_student_dashboard_renders(self):
        """Regression: annotations must not collide with Content properties."""
        make_video(self.content)
        make_pdf(self.content)
        self.client.force_login(self.student)
        response = self.client.get(reverse("student:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Shared material")

    def test_student_materials_page_renders(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("student:materials"))
        self.assertEqual(response.status_code, 200)

    def test_admin_content_list_renders(self):
        """Regression: admin annotations must not collide with Content properties."""
        make_video(self.content)
        make_pdf(self.content)
        self.client.force_login(self.admin)
        response = self.client.get(reverse("contents_admin:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Shared material")


class ContentFileServiceTests(MediaIsolationMixin, TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.topic = make_topic()
        self.content = make_content(self.topic)
        self.first = make_pdf(self.content, display_order=1)
        self.second = make_pdf(self.content, display_order=2)

    def test_add_files_assigns_sequential_order(self):
        uploads = [
            SimpleUploadedFile("a.pdf", PDF_BYTES),
            SimpleUploadedFile("b.pdf", PDF_BYTES),
        ]
        created = add_files_to_content(self.content, uploads, self.admin)
        self.assertEqual([item.display_order for item in created], [3, 4])

    def test_move_file_up_and_down(self):
        self.assertTrue(move_content_file(self.second, "up"))
        self.second.refresh_from_db()
        self.first.refresh_from_db()
        self.assertEqual(self.second.display_order, 1)
        self.assertEqual(self.first.display_order, 2)

        self.assertFalse(move_content_file(self.second, "up"))
        self.assertTrue(move_content_file(self.second, "down"))

    def test_replace_file_keeps_type(self):
        replacement = SimpleUploadedFile("new.pdf", PDF_BYTES)
        replace_content_file(self.first, replacement, self.admin)
        self.first.refresh_from_db()
        self.assertEqual(self.first.file_type, "pdf")
        self.assertEqual(self.first.original_filename, "new.pdf")

    def test_delete_file_removes_record(self):
        file_id = self.first.pk
        delete_content_file(self.first, self.admin)
        self.assertFalse(self.content.files.filter(pk=file_id).exists())
