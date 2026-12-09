from __future__ import annotations

import re
from pathlib import PurePosixPath
from urllib.parse import quote, urlencode

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import is_admin
from apps.activity_logs.models import ActivityLog
from apps.activity_logs.services import log_activity
from apps.contents.models import ContentFile
from apps.contents.permissions import active_share_for, can_access_file
from apps.streaming.hls import hls_dir_for, key_path_for, playlist_path_for
from apps.streaming.http import private_file_response
from apps.streaming.models import PlaybackSession
from apps.streaming.services import (
    PlaybackAuthorizationError,
    create_playback_session,
    end_session,
    require_valid_token,
)

from .tokens import PURPOSE_PDF, PURPOSE_STREAM, issue_token

SEGMENT_RE = re.compile(r"^seg_\d{5,8}\.ts$")


def _get_file(file_uuid, file_type: str | None = None) -> ContentFile:
    queryset = ContentFile.objects.select_related("content", "content__topic")
    if file_type:
        queryset = queryset.filter(file_type=file_type)
    file_obj = queryset.filter(uuid=file_uuid).first()
    if file_obj is None:
        raise Http404
    return file_obj


def _watermark(user) -> str:
    name = user.get_full_name() if hasattr(user, "get_full_name") else user.username
    year = timezone.now().year
    return f"Shared with {name} | SiliconArray {year}, All Rights Reserved."


def _back_url(user, content):
    if is_admin(user):
        return reverse("contents_admin:detail", kwargs={"pk": content.pk})
    return reverse("student:content_detail", kwargs={"pk": content.pk})


@login_required
def watch_video(request, file_uuid):
    file_obj = _get_file(file_uuid, ContentFile.FileType.VIDEO)
    if not can_access_file(request.user, file_obj):
        raise PermissionDenied("You do not have access to this video.")

    content = file_obj.content
    # Raw delivery is a compatibility fallback, never a privileged bypass: when
    # it is disabled, administrators wait for HLS too.
    allowed_fallback = settings.ALLOW_RAW_VIDEO_FALLBACK

    source_url = ""
    source_kind = ""
    session = None
    token = ""

    if file_obj.hls_status == ContentFile.HlsStatus.READY:
        source_kind = "hls"
    elif file_obj.hls_status == ContentFile.HlsStatus.FAILED and allowed_fallback:
        source_kind = "raw"
    elif is_admin(request.user) and allowed_fallback:
        # Admins may preview the original while packaging runs.
        source_kind = "raw"
    elif file_obj.hls_status == ContentFile.HlsStatus.PENDING:
        source_kind = ""
    elif file_obj.hls_status == ContentFile.HlsStatus.PROCESSING:
        source_kind = ""

    if source_kind:
        share = None if is_admin(request.user) else active_share_for(request.user, content)
        if not is_admin(request.user) and not share:
            raise PermissionDenied("You do not have access to this video.")
        session = create_playback_session(request.user, file_obj, share)
        token = issue_token(
            request.user,
            file_obj,
            PURPOSE_STREAM,
            session_id=session.pk,
        )
        if source_kind == "hls":
            source_url = reverse("streaming:hls_playlist", kwargs={"file_uuid": file_obj.uuid})
        else:
            source_url = reverse("streaming:raw_video", kwargs={"file_uuid": file_obj.uuid})
        source_url = f"{source_url}?{urlencode({'t': token})}"

    return render(
        request,
        "streaming/video.html",
        {
            "content_file": file_obj,
            "content": content,
            "is_admin_view": is_admin(request.user),
            "watermark": _watermark(request.user),
            "source_url": source_url,
            "source_kind": source_kind,
            "session_id": str(session.pk) if session else "",
            "back_url": _back_url(request.user, content),
            "can_play": bool(source_url),
            "hls_status": file_obj.get_hls_status_display(),
        },
    )


@login_required
def watch_pdf(request, file_uuid):
    file_obj = _get_file(file_uuid, ContentFile.FileType.PDF)
    if not can_access_file(request.user, file_obj):
        raise PermissionDenied("You do not have access to this document.")

    content = file_obj.content
    token = issue_token(request.user, file_obj, PURPOSE_PDF)
    data_url = (
        reverse("streaming:pdf_data", kwargs={"file_uuid": file_obj.uuid})
        + "?"
        + urlencode({"t": token})
    )

    if not is_admin(request.user):
        log_activity(
            request.user,
            ActivityLog.Type.PDF_VIEW,
            content=content,
            request=request,
            metadata={
                "file_id": str(file_obj.uuid),
                "filename": file_obj.original_filename,
            },
        )

    return render(
        request,
        "streaming/pdf.html",
        {
            "content_file": file_obj,
            "content": content,
            "is_admin_view": is_admin(request.user),
            "watermark": _watermark(request.user),
            "pdf_data_url": data_url,
            "back_url": _back_url(request.user, content),
            "display_name": file_obj.original_filename,
        },
    )


@login_required
def pdf_data(request, file_uuid):
    file_obj = _get_file(file_uuid, ContentFile.FileType.PDF)
    token = request.GET.get("t", "")
    try:
        require_valid_token(request, file_obj, token, PURPOSE_PDF)
    except PlaybackAuthorizationError:
        raise PermissionDenied("This document link is invalid or has expired.")

    try:
        handle = file_obj.file.open("rb")
    except FileNotFoundError:
        raise Http404

    return private_file_response(
        request,
        handle,
        "application/pdf",
        filename="document.pdf",
    )


@login_required
def hls_playlist(request, file_uuid):
    file_obj = _get_file(file_uuid, ContentFile.FileType.VIDEO)
    token = request.GET.get("t", "")
    try:
        require_valid_token(request, file_obj, token, PURPOSE_STREAM)
    except PlaybackAuthorizationError:
        raise PermissionDenied("Playback authorization is invalid or has expired.")

    playlist_path = playlist_path_for(file_obj)
    if not playlist_path.exists() or file_obj.hls_status != ContentFile.HlsStatus.READY:
        raise Http404("This video is not ready for playback.")

    try:
        content = playlist_path.read_text(encoding="utf-8")
    except OSError:
        raise Http404

    query = urlencode({"t": token})
    segment_base = reverse(
        "streaming:hls_segment", kwargs={"file_uuid": file_obj.uuid, "segment_name": "SEGMENT"}
    ).replace("SEGMENT", "{segment}")
    key_url = reverse("streaming:hls_key", kwargs={"file_uuid": file_obj.uuid}) + "?" + query

    output_lines: list[str] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if line.startswith("#EXT-X-KEY"):
            line = re.sub(r'URI="[^"]*"', f'URI="{key_url}"', line)
            output_lines.append(line)
        elif line and not line.startswith("#"):
            segment_name = PurePosixPath(line).name
            if SEGMENT_RE.match(segment_name):
                output_lines.append(
                    segment_base.replace("{segment}", quote(segment_name)) + "?" + query
                )
            else:
                # Refuse to rewrite anything unexpected.
                continue
        else:
            output_lines.append(line)

    response = HttpResponse(
        "\n".join(output_lines) + "\n",
        content_type="application/vnd.apple.mpegurl",
    )
    response["Cache-Control"] = "private, no-store"
    response["Content-Disposition"] = 'inline; filename="stream.m3u8"'
    return response


@login_required
def hls_key(request, file_uuid):
    file_obj = _get_file(file_uuid, ContentFile.FileType.VIDEO)
    token = request.GET.get("t", "")
    try:
        require_valid_token(request, file_obj, token, PURPOSE_STREAM)
    except PlaybackAuthorizationError:
        raise PermissionDenied("Playback authorization is invalid or has expired.")

    key_path = key_path_for(file_obj)
    if not key_path.exists():
        raise Http404
    response = HttpResponse(key_path.read_bytes(), content_type="application/octet-stream")
    response["Cache-Control"] = "private, no-store"
    response["Content-Length"] = str(len(response.content))
    return response


@login_required
def hls_segment(request, file_uuid, segment_name):
    file_obj = _get_file(file_uuid, ContentFile.FileType.VIDEO)
    if not SEGMENT_RE.match(segment_name):
        raise Http404
    token = request.GET.get("t", "")
    try:
        require_valid_token(request, file_obj, token, PURPOSE_STREAM)
    except PlaybackAuthorizationError:
        raise PermissionDenied("Playback authorization is invalid or has expired.")

    base = hls_dir_for(file_obj).resolve()
    segment_path = (base / segment_name).resolve()
    if base not in segment_path.parents or not segment_path.exists():
        raise Http404

    try:
        handle = segment_path.open("rb")
    except OSError:
        raise Http404
    return private_file_response(
        request,
        handle,
        "video/mp2t",
        filename="segment.ts",
    )


@login_required
def raw_video(request, file_uuid):
    if not settings.ALLOW_RAW_VIDEO_FALLBACK:
        raise Http404
    file_obj = _get_file(file_uuid, ContentFile.FileType.VIDEO)
    token = request.GET.get("t", "")
    try:
        require_valid_token(request, file_obj, token, PURPOSE_STREAM)
    except PlaybackAuthorizationError:
        raise PermissionDenied("Playback authorization is invalid or has expired.")

    if not can_access_file(request.user, file_obj):
        raise PermissionDenied("You do not have access to this video.")

    try:
        handle = file_obj.file.open("rb")
    except FileNotFoundError:
        raise Http404

    return private_file_response(
        request,
        handle,
        file_obj.mime_type or "video/mp4",
        filename="video.mp4",
    )


@login_required
@require_POST
def session_end(request, session_id):
    session = PlaybackSession.objects.filter(pk=session_id, user=request.user).first()
    if not session:
        return JsonResponse({"ok": False}, status=404)
    end_session(session)
    return JsonResponse({"ok": True})
