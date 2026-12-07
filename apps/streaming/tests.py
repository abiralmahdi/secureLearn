from __future__ import annotations

import html
import re
import time
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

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
from apps.sharing.services import revoke_share
from apps.streaming.hls import hls_dir_for
from apps.streaming.models import PlaybackSession
from apps.streaming.services import create_playback_session
from apps.streaming.tokens import (
    PURPOSE_PDF,
    PURPOSE_STREAM,
    issue_token,
    load_token,
)

PLAYLIST = """#EXTM3U
#EXT-X-VERSION:3
#EXT-X-TARGETDURATION:6
#EXT-X-MEDIA-SEQUENCE:0
#EXT-X-PLAYLIST-TYPE:VOD
#EXT-X-KEY:METHOD=AES-128,URI="key.bin",IV=0x00112233445566778899aabbccddeeff
#EXTINF:6.000000,
seg_00000.ts
#EXT-X-ENDLIST
"""

KEY_BYTES = b"0123456789abcdef"
SEGMENT_BYTES = b"TS-SEGMENT-DATA"


def extract_attr(attribute: str, markup: str):
    match = re.search(rf'{attribute}="([^"]+)"', markup)
    return html.unescape(match.group(1)) if match else None


class StreamingBase(MediaIsolationMixin, TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.student = make_user(username="stream_student")
        self.other = make_user(username="other_stream_student")
        self.topic = make_topic()
        self.content = make_content(self.topic)
        self.share = make_share(self.content, self.student)
        self.video = make_video(self.content)
        self.pdf = make_pdf(self.content)

    def write_hls(self):
        destination = hls_dir_for(self.video)
        destination.mkdir(parents=True, exist_ok=True)
        (destination / "key.bin").write_bytes(KEY_BYTES)
        (destination / "seg_00000.ts").write_bytes(SEGMENT_BYTES)
        (destination / "index.m3u8").write_text(PLAYLIST, encoding="utf-8")

    def watch_video_page(self, client=None):
        client = client or self.client
        return client.get(reverse("streaming:watch_video", args=[self.video.uuid]))

    def watch_pdf_page(self, client=None):
        client = client or self.client
        return client.get(reverse("streaming:watch_pdf", args=[self.pdf.uuid]))


class WatchAccessTests(StreamingBase):
    def test_shared_student_can_open_video(self):
        self.client.force_login(self.student)
        response = self.watch_video_page()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(extract_attr("data-source", response.content.decode()))
        self.assertTrue(PlaybackSession.objects.filter(user=self.student).exists())

    def test_unshared_student_cannot_open_video(self):
        self.client.force_login(self.other)
        response = self.watch_video_page()
        self.assertEqual(response.status_code, 403)

    def test_shared_student_can_open_pdf(self):
        self.client.force_login(self.student)
        response = self.watch_pdf_page()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(extract_attr("data-url", response.content.decode()))

    def test_unshared_student_cannot_open_pdf(self):
        self.client.force_login(self.other)
        response = self.watch_pdf_page()
        self.assertEqual(response.status_code, 403)

    def test_admin_can_open_any_video(self):
        self.client.force_login(self.admin)
        response = self.watch_video_page()
        self.assertEqual(response.status_code, 200)

    def test_anonymous_is_redirected(self):
        response = self.client.get(
            reverse("streaming:watch_video", args=[self.video.uuid])
        )
        self.assertEqual(response.status_code, 302)


class HlsEndpointTests(StreamingBase):
    def setUp(self):
        super().setUp()
        self.write_hls()
        self.client.force_login(self.student)
        page = self.watch_video_page()
        self.source_url = extract_attr("data-source", page.content.decode())

    def test_playlist_rewrites_key_and_segment_urls(self):
        response = self.client.get(self.source_url)
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn("/key?t=", body)
        self.assertIn("/segment/seg_00000.ts?t=", body)
        self.assertIn("IV=0x", body)

    def test_key_endpoint_returns_encryption_key(self):
        body = self.client.get(self.source_url).content.decode()
        key_url = extract_attr("URI", body)
        response = self.client.get(key_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, KEY_BYTES)

    def test_segment_endpoint_returns_bytes(self):
        """Regression: raw file handles have no .size attribute."""
        body = self.client.get(self.source_url).content.decode()
        segment_url = next(
            line for line in body.splitlines() if line and not line.startswith("#")
        )
        response = self.client.get(segment_url)
        self.assertEqual(response.status_code, 200)
        payload = b"".join(response.streaming_content)
        self.assertEqual(payload, SEGMENT_BYTES)

    def test_segment_supports_single_range(self):
        body = self.client.get(self.source_url).content.decode()
        segment_url = next(
            line for line in body.splitlines() if line and not line.startswith("#")
        )
        response = self.client.get(segment_url, HTTP_RANGE="bytes=0-3")
        self.assertEqual(response.status_code, 206)
        payload = b"".join(response.streaming_content)
        self.assertEqual(payload, SEGMENT_BYTES[:4])
        self.assertEqual(response["Content-Range"], f"bytes 0-3/{len(SEGMENT_BYTES)}")

    def test_missing_token_is_forbidden(self):
        url = reverse("streaming:hls_playlist", args=[self.video.uuid])
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_tampered_token_is_forbidden(self):
        tampered = self.source_url[:-3] + "abc"
        self.assertEqual(self.client.get(tampered).status_code, 403)

    def test_other_user_cannot_reuse_token(self):
        other_client = self.client_class()
        other_client.force_login(self.other)
        self.assertEqual(other_client.get(self.source_url).status_code, 403)

    def test_revoking_share_invalidates_existing_token(self):
        revoke_share(self.share, self.admin)
        response = self.client.get(self.source_url)
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            PlaybackSession.objects.filter(
                user=self.student, revoked_at__isnull=False
            ).exists()
        )

    def test_unexpected_segment_names_are_rejected(self):
        from apps.streaming.views import SEGMENT_RE

        self.assertIsNone(SEGMENT_RE.match("../key.bin"))
        self.assertIsNone(SEGMENT_RE.match("key.bin"))
        self.assertIsNotNone(SEGMENT_RE.match("seg_00000.ts"))


class PdfEndpointTests(StreamingBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.student)
        page = self.watch_pdf_page()
        self.pdf_url = extract_attr("data-url", page.content.decode())

    def test_pdf_data_is_served_inline_with_safe_filename(self):
        response = self.client.get(self.pdf_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("inline", response["Content-Disposition"])
        self.assertIn("document.pdf", response["Content-Disposition"])
        self.assertNotIn(self.pdf.file.name.split("/")[-1], response["Content-Disposition"])
        payload = b"".join(response.streaming_content)
        self.assertTrue(payload.startswith(b"%PDF"))

    def test_pdf_token_cannot_be_used_by_another_user(self):
        other_client = self.client_class()
        other_client.force_login(self.other)
        self.assertEqual(other_client.get(self.pdf_url).status_code, 403)

    def test_pdf_token_required(self):
        url = reverse("streaming:pdf_data", args=[self.pdf.uuid])
        self.assertEqual(self.client.get(url).status_code, 403)


class TokenTests(TestCase):
    def setUp(self):
        self.file = SimpleNamespace(uuid=uuid.uuid4(), content_id=7)
        self.user = SimpleNamespace(pk=42)

    def test_round_trip(self):
        token = issue_token(self.user, self.file, PURPOSE_PDF)
        payload = load_token(token, PURPOSE_PDF)
        self.assertIsNotNone(payload)
        self.assertEqual(payload["u"], 42)
        self.assertEqual(payload["f"], str(self.file.uuid))

    def test_purpose_mismatch_rejected(self):
        token = issue_token(self.user, self.file, PURPOSE_PDF)
        self.assertIsNone(load_token(token, PURPOSE_STREAM))

    def test_tampered_token_rejected(self):
        token = issue_token(self.user, self.file, PURPOSE_PDF)
        self.assertIsNone(load_token(token + "x", PURPOSE_PDF))

    def test_expired_payload_rejected(self):
        old = time.time() - 10_000
        with patch("apps.streaming.tokens.time.time", return_value=old):
            token = issue_token(self.user, self.file, PURPOSE_STREAM)
        self.assertIsNone(load_token(token, PURPOSE_STREAM))

    def test_empty_token_rejected(self):
        self.assertIsNone(load_token("", PURPOSE_STREAM))
        self.assertIsNone(load_token(None, PURPOSE_STREAM))


class SessionPolicyTests(StreamingBase):
    def test_same_file_session_is_replaced(self):
        first = create_playback_session(self.student, self.video, self.share)
        second = create_playback_session(self.student, self.video, self.share)
        first.refresh_from_db()
        self.assertIsNotNone(first.revoked_at)
        self.assertEqual(first.revoked_reason, "replaced")
        self.assertIsNone(second.revoked_at)

    @override_settings(MAX_CONCURRENT_STREAMS=2)
    def test_concurrency_limit_revokes_oldest_session(self):
        files = [make_video(self.content) for _ in range(3)]
        for file_obj in files:
            create_playback_session(self.student, file_obj, self.share)

        live = PlaybackSession.objects.filter(
            user=self.student, revoked_at__isnull=True
        )
        self.assertEqual(live.count(), 2)
        self.assertEqual(
            PlaybackSession.objects.filter(
                user=self.student, revoked_reason="concurrency_limit"
            ).count(),
            1,
        )

    def test_concurrency_limit_does_not_apply_to_admins(self):
        files = [make_video(self.content) for _ in range(3)]
        for file_obj in files:
            create_playback_session(self.admin, file_obj, None)
        self.assertEqual(
            PlaybackSession.objects.filter(
                user=self.admin, revoked_at__isnull=True
            ).count(),
            3,
        )

    def test_session_end_endpoint_revokes_session(self):
        self.client.force_login(self.student)
        page = self.watch_video_page()
        end_url = extract_attr("data-session-end-url", page.content.decode())
        self.assertTrue(end_url)

        response = self.client.post(end_url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        session = PlaybackSession.objects.get(user=self.student)
        self.assertEqual(session.revoked_reason, "client_ended")


class RawFallbackTests(StreamingBase):
    @override_settings(ALLOW_RAW_VIDEO_FALLBACK=False)
    def test_raw_endpoint_is_disabled_for_everyone(self):
        url = reverse("streaming:raw_video", args=[self.video.uuid])
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(url).status_code, 404)

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 404)

    @override_settings(ALLOW_RAW_VIDEO_FALLBACK=False)
    def test_admin_waits_for_hls_when_fallback_disabled(self):
        self.client.force_login(self.admin)
        self.video.hls_status = self.video.HlsStatus.FAILED
        self.video.save(update_fields=["hls_status"])
        response = self.watch_video_page()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(extract_attr("data-source", response.content.decode()))
