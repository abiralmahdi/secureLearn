from __future__ import annotations

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.common.testing import (
    MediaIsolationMixin,
    make_admin,
    make_content,
    make_share,
    make_topic,
    make_user,
    make_video,
)
from apps.sharing.models import ContentShare
from apps.sharing.services import revoke_share, revoke_shares, share_content
from apps.streaming.models import PlaybackSession


class ShareServiceTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.student = make_user(username="share_student")
        self.other = make_user(username="other_student")
        self.content = make_content(make_topic())

    def test_share_creates_active_grant(self):
        granted, already = share_content(self.content, [self.student], self.admin)
        self.assertEqual((granted, already), (1, 0))
        share = ContentShare.objects.get(content=self.content, student=self.student)
        self.assertTrue(share.is_active)
        self.assertEqual(share.shared_by, self.admin)

    def test_sharing_twice_is_idempotent(self):
        share_content(self.content, [self.student], self.admin)
        granted, already = share_content(self.content, [self.student], self.admin)
        self.assertEqual((granted, already), (0, 1))
        self.assertEqual(ContentShare.objects.filter(content=self.content).count(), 1)

    def test_unique_constraint_blocks_duplicate_rows(self):
        make_share(self.content, self.student)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContentShare.objects.create(content=self.content, student=self.student)

    def test_revoke_marks_row_and_revokes_sessions(self):
        share = make_share(self.content, self.student)
        video = make_video(self.content)
        session = PlaybackSession.objects.create(
            user=self.student,
            content_file=video,
            share=share,
            expires_at=timezone.now() + timezone.timedelta(hours=1),
        )

        self.assertTrue(revoke_share(share, self.admin))
        share.refresh_from_db()
        session.refresh_from_db()
        self.assertFalse(share.is_active)
        self.assertIsNotNone(share.revoked_at)
        self.assertEqual(share.revoked_by, self.admin)
        self.assertIsNotNone(session.revoked_at)

    def test_reactivation_reuses_existing_row(self):
        share = make_share(self.content, self.student)
        revoke_share(share, self.admin)
        original_pk = share.pk

        granted, already = share_content(self.content, [self.student], self.admin)
        self.assertEqual((granted, already), (1, 0))
        share.refresh_from_db()
        self.assertEqual(share.pk, original_pk)
        self.assertTrue(share.is_active)
        self.assertIsNone(share.revoked_at)
        self.assertEqual(ContentShare.objects.filter(content=self.content).count(), 1)

    def test_inactive_students_are_skipped(self):
        self.student.is_active = False
        self.student.save(update_fields=["is_active"])
        granted, already = share_content(self.content, [self.student], self.admin)
        self.assertEqual((granted, already), (0, 0))
        self.assertFalse(ContentShare.objects.filter(content=self.content).exists())

    def test_bulk_revoke_counts_only_active_rows(self):
        make_share(self.content, self.student)
        revoked = revoke_shares(self.content, [self.student.pk, self.other.pk], self.admin)
        self.assertEqual(revoked, 1)


class SharingViewTests(MediaIsolationMixin, TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.student = make_user(username="search_student", full_name="Aditi Sharma")
        self.content = make_content(make_topic())

    def test_search_requires_admin(self):
        response = self.client.get(reverse("sharing:student_search"), {"q": "aditi"})
        self.assertEqual(response.status_code, 302)  # anonymous → login

        self.client.force_login(self.student)
        response = self.client.get(reverse("sharing:student_search"), {"q": "aditi"})
        self.assertEqual(response.status_code, 403)

    def test_search_returns_matching_students(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("sharing:student_search"), {"q": "aditi", "content": self.content.pk}
        )
        self.assertEqual(response.status_code, 200)
        results = response.json()["results"]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["username"], "search_student")
        self.assertFalse(results[0]["already_shared"])

    def test_search_marks_already_shared_students(self):
        make_share(self.content, self.student)
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("sharing:student_search"), {"q": "aditi", "content": self.content.pk}
        )
        self.assertTrue(response.json()["results"][0]["already_shared"])

    def test_share_and_revoke_endpoints(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("sharing:share", args=[self.content.pk]),
            {"student_ids": [self.student.pk]},
        )
        self.assertRedirects(
            response, reverse("contents_admin:detail", args=[self.content.pk])
        )
        self.assertTrue(
            ContentShare.objects.filter(
                content=self.content, student=self.student, is_active=True
            ).exists()
        )

        response = self.client.post(
            reverse("sharing:revoke", args=[self.content.pk]),
            {"student_ids": [self.student.pk]},
        )
        self.assertRedirects(
            response, reverse("contents_admin:detail", args=[self.content.pk])
        )
        self.assertFalse(
            ContentShare.objects.get(content=self.content, student=self.student).is_active
        )
