from __future__ import annotations

from django.test import TestCase
from django.urls import reverse

from apps.common.testing import make_admin, make_content, make_topic, make_user
from apps.topics.models import Topic


class TopicManagementTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.topic = make_topic("Databases")

    def test_topic_delete_is_blocked_while_it_has_content(self):
        make_content(self.topic)
        self.client.force_login(self.admin)
        response = self.client.post(reverse("topics:delete", args=[self.topic.pk]))
        self.assertRedirects(response, reverse("topics:list"))
        self.assertTrue(Topic.objects.filter(pk=self.topic.pk).exists())

    def test_empty_topic_can_be_deleted(self):
        topic_id = self.topic.pk
        self.client.force_login(self.admin)
        response = self.client.post(reverse("topics:delete", args=[topic_id]))
        self.assertRedirects(response, reverse("topics:list"))
        self.assertFalse(Topic.objects.filter(pk=topic_id).exists())

    def test_students_cannot_delete_topics(self):
        student = make_user()
        self.client.force_login(student)
        response = self.client.post(reverse("topics:delete", args=[self.topic.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Topic.objects.filter(pk=self.topic.pk).exists())

    def test_topic_list_renders_for_admin(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("topics:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Databases")
