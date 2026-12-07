from __future__ import annotations

from django.test import TestCase
from django.urls import reverse

from apps.activity_logs.models import ActivityLog
from apps.common.testing import (
    MediaIsolationMixin,
    make_admin,
    make_content,
    make_pdf,
    make_share,
    make_topic,
    make_user,
    make_video,
)


class ActivityLoggingTests(MediaIsolationMixin, TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.student = make_user(username="logged_student")
        self.topic = make_topic()
        self.content = make_content(self.topic)
        self.share = make_share(self.content, self.student, shared_by=self.admin)
        self.video = make_video(self.content)
        self.pdf = make_pdf(self.content)

    def test_content_view_is_logged(self):
        self.client.force_login(self.student)
        self.client.get(reverse("student:content_detail", args=[self.content.pk]))
        self.assertTrue(
            ActivityLog.objects.filter(
                user=self.student,
                activity_type=ActivityLog.Type.CONTENT_VIEW,
                content=self.content,
            ).exists()
        )

    def test_pdf_view_is_logged(self):
        self.client.force_login(self.student)
        self.client.get(reverse("streaming:watch_pdf", args=[self.pdf.uuid]))
        self.assertTrue(
            ActivityLog.objects.filter(
                user=self.student,
                activity_type=ActivityLog.Type.PDF_VIEW,
                content=self.content,
            ).exists()
        )

    def test_video_playback_is_logged(self):
        self.client.force_login(self.student)
        self.client.get(reverse("streaming:watch_video", args=[self.video.uuid]))
        self.assertTrue(
            ActivityLog.objects.filter(
                user=self.student,
                activity_type=ActivityLog.Type.VIDEO_PLAY,
                content=self.content,
            ).exists()
        )

    def test_admin_activity_list_is_admin_only(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("activity_logs:list"))
        self.assertEqual(response.status_code, 403)

        self.client.force_login(self.admin)
        response = self.client.get(reverse("activity_logs:list"))
        self.assertEqual(response.status_code, 200)
