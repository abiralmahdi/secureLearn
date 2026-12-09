from __future__ import annotations

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.common.testing import make_admin, make_user
from apps.secure_links.models import MaskedLink, MaskedLinkAccess
from apps.secure_links.services import (
    add_users_to_link,
    consume_masked_link,
    create_masked_link,
    reactivate_masked_link,
    revoke_masked_link,
)

SAMPLE_URL = "https://us02web.zoom.us/rec/share/example-token"


def make_link(*, expires_in_hours: int = 24, **kwargs) -> MaskedLink:
    return MaskedLink.objects.create(
        title=kwargs.pop("title", "Week 3 recording"),
        destination_url=kwargs.pop("destination_url", SAMPLE_URL),
        expires_at=kwargs.pop(
            "expires_at", timezone.now() + timedelta(hours=expires_in_hours)
        ),
        **kwargs,
    )


class MaskedLinkServiceTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.user = make_user(username="link_user")
        self.other = make_user(username="other_link_user")

    def test_create_grants_only_selected_active_users(self):
        inactive = make_user(username="inactive_link_user", is_active=False)
        link, granted = create_masked_link(
            title="Recording",
            destination_url=SAMPLE_URL,
            expires_at=timezone.now() + timedelta(hours=2),
            users=[self.user, inactive],
            actor=self.admin,
        )
        self.assertEqual(granted, 1)
        self.assertTrue(link.token)
        self.assertEqual(link.created_by, self.admin)
        self.assertTrue(link.is_available)
        self.assertEqual(link.accesses.count(), 1)
        self.assertEqual(link.accesses.first().user, self.user)

    def test_add_users_is_idempotent(self):
        link = make_link()
        self.assertEqual(add_users_to_link(link, [self.user], self.admin), 1)
        self.assertEqual(add_users_to_link(link, [self.user], self.admin), 0)
        self.assertEqual(link.accesses.count(), 1)

    def test_consume_is_single_use_per_user(self):
        link = make_link()
        MaskedLinkAccess.objects.create(link=link, user=self.user, granted_by=self.admin)

        destination, reason = consume_masked_link(link.pk, self.user)
        self.assertEqual(reason, "ok")
        self.assertEqual(destination, SAMPLE_URL)

        access = MaskedLinkAccess.objects.get(link=link, user=self.user)
        self.assertIsNotNone(access.used_at)

        destination, reason = consume_masked_link(link.pk, self.user)
        self.assertIsNone(destination)
        self.assertEqual(reason, "used")

    def test_each_recipient_has_its_own_single_use(self):
        link = make_link()
        add_users_to_link(link, [self.user, self.other], self.admin)

        self.assertEqual(consume_masked_link(link.pk, self.user)[1], "ok")
        self.assertEqual(consume_masked_link(link.pk, self.other)[1], "ok")

    def test_ungranted_user_cannot_consume(self):
        link = make_link()
        destination, reason = consume_masked_link(link.pk, self.other)
        self.assertIsNone(destination)
        self.assertEqual(reason, "not_granted")

    def test_expired_link_cannot_be_consumed(self):
        link = make_link(expires_at=timezone.now() - timedelta(minutes=1))
        add_users_to_link(link, [self.user], self.admin)
        destination, reason = consume_masked_link(link.pk, self.user)
        self.assertIsNone(destination)
        self.assertEqual(reason, "expired")

    def test_revoked_link_cannot_be_consumed(self):
        link = make_link()
        add_users_to_link(link, [self.user], self.admin)
        self.assertTrue(revoke_masked_link(link, self.admin))

        destination, reason = consume_masked_link(link.pk, self.user)
        self.assertIsNone(destination)
        self.assertEqual(reason, "revoked")

    def test_reactivation_restores_revoked_link(self):
        link = make_link()
        revoke_masked_link(link, self.admin)
        self.assertTrue(reactivate_masked_link(link, self.admin))
        link.refresh_from_db()
        self.assertTrue(link.is_active)
        self.assertIsNone(link.revoked_at)

    def test_expired_link_cannot_be_reactivated(self):
        link = make_link(expires_at=timezone.now() - timedelta(minutes=1))
        revoke_masked_link(link, self.admin)
        self.assertFalse(reactivate_masked_link(link, self.admin))

    def test_multi_use_link_allows_repeat_until_expiry(self):
        link = make_link(single_use=False)
        add_users_to_link(link, [self.user], self.admin)

        self.assertEqual(consume_masked_link(link.pk, self.user)[1], "ok")
        self.assertEqual(consume_masked_link(link.pk, self.user)[1], "ok")

        access = MaskedLinkAccess.objects.get(link=link, user=self.user)
        self.assertEqual(access.open_count, 2)
        self.assertIsNotNone(access.last_opened_at)

    def test_multi_use_link_stops_at_expiry(self):
        link = make_link(
            single_use=False, expires_at=timezone.now() - timedelta(minutes=1)
        )
        add_users_to_link(link, [self.user], self.admin)
        destination, reason = consume_masked_link(link.pk, self.user)
        self.assertIsNone(destination)
        self.assertEqual(reason, "expired")


class MaskedLinkViewTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.user = make_user(username="view_link_user")
        self.other = make_user(username="view_other_user")
        self.link = make_link()
        MaskedLinkAccess.objects.create(
            link=self.link, user=self.user, granted_by=self.admin
        )

    def test_resolve_requires_login(self):
        response = self.client.get(
            reverse("secure_links_public:resolve", args=[self.link.token])
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_ungranted_user_gets_404(self):
        self.client.force_login(self.other)
        response = self.client.get(
            reverse("secure_links_public:resolve", args=[self.link.token])
        )
        self.assertEqual(response.status_code, 404)

    def test_granted_user_redirects_once(self):
        self.client.force_login(self.user)
        url = reverse("secure_links_public:resolve", args=[self.link.token])

        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], SAMPLE_URL)

        response = self.client.get(url)
        self.assertEqual(response.status_code, 410)

    def test_multi_use_link_redirects_repeatedly(self):
        link = make_link(single_use=False)
        MaskedLinkAccess.objects.create(
            link=link, user=self.user, granted_by=self.admin
        )
        self.client.force_login(self.user)
        url = reverse("secure_links_public:resolve", args=[link.token])

        self.assertEqual(self.client.get(url).status_code, 302)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], SAMPLE_URL)

    def test_admin_preview_does_not_consume_a_grant(self):
        self.client.force_login(self.admin)
        url = reverse("secure_links_public:resolve", args=[self.link.token])

        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], SAMPLE_URL)
        self.assertFalse(
            MaskedLinkAccess.objects.filter(link=self.link, user=self.admin).exists()
        )
        access = MaskedLinkAccess.objects.get(link=self.link, user=self.user)
        self.assertIsNone(access.used_at)
        self.assertEqual(access.open_count, 0)

    def test_admin_preview_of_expired_link_is_unavailable(self):
        expired = make_link(expires_at=timezone.now() - timedelta(minutes=1))
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("secure_links_public:resolve", args=[expired.token])
        )
        self.assertEqual(response.status_code, 410)

    def test_student_page_never_renders_destination(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("secure_links:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Week 3 recording")
        self.assertNotContains(response, "us02web.zoom.us/rec/share")
        self.assertContains(response, self.link.token)

    def test_admin_creates_link_through_form(self):
        self.client.force_login(self.admin)
        expires_at = timezone.localtime(timezone.now() + timedelta(hours=6))
        response = self.client.post(
            reverse("secure_links_admin:create"),
            {
                "title": "New recording",
                "destination_url": SAMPLE_URL,
                "expires_at": expires_at.strftime("%Y-%m-%dT%H:%M"),
                "notes": "For the morning cohort",
                "single_use": "on",
                "users": [self.user.pk],
            },
        )
        link = MaskedLink.objects.get(title="New recording")
        self.assertRedirects(
            response, reverse("secure_links_admin:detail", args=[link.pk])
        )
        self.assertEqual(link.created_by, self.admin)
        self.assertTrue(link.single_use)
        self.assertTrue(link.accesses.filter(user=self.user).exists())

    def test_admin_can_create_multi_use_link(self):
        self.client.force_login(self.admin)
        expires_at = timezone.localtime(timezone.now() + timedelta(hours=6))
        self.client.post(
            reverse("secure_links_admin:create"),
            {
                "title": "Reusable link",
                "destination_url": SAMPLE_URL,
                "expires_at": expires_at.strftime("%Y-%m-%dT%H:%M"),
                "users": [self.user.pk],
            },
        )
        link = MaskedLink.objects.get(title="Reusable link")
        self.assertFalse(link.single_use)

    def test_any_web_destination_is_accepted(self):
        self.client.force_login(self.admin)
        expires_at = timezone.localtime(timezone.now() + timedelta(hours=6))
        response = self.client.post(
            reverse("secure_links_admin:create"),
            {
                "title": "Any link",
                "destination_url": "https://example.com/recording",
                "expires_at": expires_at.strftime("%Y-%m-%dT%H:%M"),
                "users": [self.user.pk],
            },
        )
        link = MaskedLink.objects.get(title="Any link")
        self.assertRedirects(
            response, reverse("secure_links_admin:detail", args=[link.pk])
        )
        self.assertEqual(link.destination_url, "https://example.com/recording")

    def test_scheme_less_destination_defaults_to_https(self):
        self.client.force_login(self.admin)
        expires_at = timezone.localtime(timezone.now() + timedelta(hours=6))
        self.client.post(
            reverse("secure_links_admin:create"),
            {
                "title": "Pasted link",
                "destination_url": "example.com/path",
                "expires_at": expires_at.strftime("%Y-%m-%dT%H:%M"),
                "users": [self.user.pk],
            },
        )
        link = MaskedLink.objects.get(title="Pasted link")
        self.assertEqual(link.destination_url, "https://example.com/path")

    def test_unsafe_scheme_is_rejected(self):
        self.client.force_login(self.admin)
        expires_at = timezone.localtime(timezone.now() + timedelta(hours=6))
        response = self.client.post(
            reverse("secure_links_admin:create"),
            {
                "title": "Unsafe link",
                "destination_url": "javascript:alert(1)",
                "expires_at": expires_at.strftime("%Y-%m-%dT%H:%M"),
                "users": [self.user.pk],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MaskedLink.objects.filter(title="Unsafe link").exists())

    def test_past_expiry_is_rejected(self):
        self.client.force_login(self.admin)
        expires_at = timezone.localtime(timezone.now() - timedelta(hours=1))
        response = self.client.post(
            reverse("secure_links_admin:create"),
            {
                "title": "Expired link",
                "destination_url": SAMPLE_URL,
                "expires_at": expires_at.strftime("%Y-%m-%dT%H:%M"),
                "users": [self.user.pk],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MaskedLink.objects.filter(title="Expired link").exists())

    def test_admin_detail_hides_destination(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("secure_links_admin:detail", args=[self.link.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "us02web.zoom.us/rec/share")

    def test_admin_only_views(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("secure_links_admin:list"))
        self.assertEqual(response.status_code, 403)
