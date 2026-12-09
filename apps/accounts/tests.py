from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.forms import StudentRegistrationForm
from apps.accounts.models import User
from apps.accounts.services import set_student_active
from apps.common.testing import (
    DEFAULT_PASSWORD,
    MediaIsolationMixin,
    make_admin,
    make_content,
    make_topic,
    make_user,
    make_video,
)
from apps.streaming.models import PlaybackSession


def registration_data(**overrides):
    data = {
        "full_name": "New Student",
        "username": "newstudent",
        "email": "new.student@example.com",
        "contact_number": "+91 98765 43210",
        "password1": DEFAULT_PASSWORD,
        "password2": DEFAULT_PASSWORD,
    }
    data.update(overrides)
    return data


class RegistrationTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_registration_creates_student_and_logs_in(self):
        response = self.client.post(reverse("accounts:register"), registration_data())
        self.assertRedirects(response, reverse("student:dashboard"))

        user = User.objects.get(username="newstudent")
        self.assertEqual(user.role, User.Role.STUDENT)
        self.assertEqual(user.email, "new.student@example.com")
        self.assertTrue(user.check_password(DEFAULT_PASSWORD))
        self.assertEqual(user.plain_password, DEFAULT_PASSWORD)
        self.assertEqual(user.get_revealed_password(), DEFAULT_PASSWORD)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_student_cannot_choose_admin_role(self):
        data = registration_data()
        data["role"] = User.Role.ADMIN
        response = self.client.post(reverse("accounts:register"), data)
        self.assertRedirects(response, reverse("student:dashboard"))
        self.assertEqual(User.objects.get(username="newstudent").role, User.Role.STUDENT)

    def test_duplicate_username_is_case_insensitive(self):
        make_user(username="NewStudent", email="existing@example.com")
        form = StudentRegistrationForm(data=registration_data(username="newstudent"))
        self.assertFalse(form.is_valid())
        self.assertIn("username", form.errors)

    def test_duplicate_email_is_case_insensitive(self):
        make_user(username="someone", email="new.student@example.com")
        form = StudentRegistrationForm(
            data=registration_data(username="another", email="NEW.STUDENT@example.com")
        )
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_invalid_contact_number_rejected(self):
        form = StudentRegistrationForm(data=registration_data(contact_number="abc"))
        self.assertFalse(form.is_valid())
        self.assertIn("contact_number", form.errors)


class LoginTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_login_with_email_address(self):
        user = make_user(username="emailuser", email="emailuser@example.com")
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "EMAILUSER@example.com", "password": DEFAULT_PASSWORD},
        )
        self.assertRedirects(response, reverse("student:dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_admin_is_redirected_to_admin_dashboard(self):
        make_admin(username="boss")
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "boss", "password": DEFAULT_PASSWORD},
        )
        self.assertRedirects(response, reverse("admin_dashboard"))

    @override_settings(
        LOGIN_RATE_LIMIT_ATTEMPTS=3,
        LOGIN_RATE_LIMIT_WINDOW_SECONDS=300,
        LOGIN_RATE_LIMIT_LOCKOUT_SECONDS=900,
    )
    def test_repeated_failures_trigger_lockout(self):
        make_user(username="victim")
        url = reverse("accounts:login")
        for _ in range(3):
            response = self.client.post(
                url, {"username": "victim", "password": "wrong-password"}
            )
            self.assertEqual(response.status_code, 200)

        locked = self.client.post(
            url, {"username": "victim", "password": DEFAULT_PASSWORD}
        )
        self.assertEqual(locked.status_code, 429)


class RoleAccessTests(TestCase):
    def test_anonymous_student_area_redirects_to_login(self):
        response = self.client.get(reverse("student:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_student_cannot_open_admin_dashboard(self):
        student = make_user()
        self.client.force_login(student)
        response = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_admin_is_sent_to_admin_dashboard_from_student_area(self):
        admin = make_admin()
        self.client.force_login(admin)
        response = self.client.get(reverse("student:dashboard"))
        self.assertRedirects(response, reverse("admin_dashboard"))

    def test_student_area_works_for_active_student(self):
        student = make_user()
        self.client.force_login(student)
        response = self.client.get(reverse("student:dashboard"))
        self.assertEqual(response.status_code, 200)


class AdminUserManagementTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.student = make_user(username="managed", email="managed@example.com")

    def test_admin_detail_shows_stored_password(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("accounts_admin:student_detail", args=[self.student.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, DEFAULT_PASSWORD)

    def test_admin_edit_updates_details_and_password(self):
        self.client.force_login(self.admin)
        new_password = "BrandNewPass!2345"
        response = self.client.post(
            reverse("accounts_admin:student_edit", args=[self.student.pk]),
            {
                "full_name": "Managed User",
                "username": "managed2",
                "email": "managed2@example.com",
                "contact_number": "+91 90000 00000",
                "new_password1": new_password,
                "new_password2": new_password,
            },
        )
        self.assertRedirects(
            response,
            reverse("accounts_admin:student_detail", args=[self.student.pk]),
        )
        self.student.refresh_from_db()
        self.assertEqual(self.student.username, "managed2")
        self.assertEqual(self.student.full_name, "Managed User")
        self.assertTrue(self.student.check_password(new_password))
        self.assertEqual(self.student.get_revealed_password(), new_password)

    def test_admin_edit_without_password_keeps_the_old_one(self):
        self.client.force_login(self.admin)
        self.client.post(
            reverse("accounts_admin:student_edit", args=[self.student.pk]),
            {
                "full_name": "Managed User",
                "username": "managed",
                "email": "managed@example.com",
                "contact_number": "",
                "new_password1": "",
                "new_password2": "",
            },
        )
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(DEFAULT_PASSWORD))
        self.assertEqual(self.student.get_revealed_password(), DEFAULT_PASSWORD)

    def test_password_mismatch_is_rejected(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("accounts_admin:student_edit", args=[self.student.pk]),
            {
                "full_name": self.student.full_name,
                "username": self.student.username,
                "email": self.student.email,
                "contact_number": "",
                "new_password1": "BrandNewPass!2345",
                "new_password2": "DifferentPass!2345",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(DEFAULT_PASSWORD))

    def test_student_cannot_edit_users(self):
        self.client.force_login(self.student)
        response = self.client.get(
            reverse("accounts_admin:student_edit", args=[self.student.pk])
        )
        self.assertEqual(response.status_code, 403)


class DeactivationTests(MediaIsolationMixin, TestCase):
    def test_deactivation_kills_sessions_and_blocks_access(self):
        admin = make_admin()
        student = make_user()
        topic = make_topic()
        content = make_content(topic)
        video = make_video(content)
        session = PlaybackSession.objects.create(
            user=student,
            content_file=video,
            expires_at=timezone.now() + timezone.timedelta(hours=1),
        )

        set_student_active(student, False, actor=admin)

        student.refresh_from_db()
        session.refresh_from_db()
        self.assertFalse(student.is_active)
        self.assertIsNotNone(session.revoked_at)
        self.assertEqual(session.revoked_reason, "account_deactivated")

        self.client.force_login(student)
        response = self.client.get(reverse("student:dashboard"))
        self.assertEqual(response.status_code, 302)
