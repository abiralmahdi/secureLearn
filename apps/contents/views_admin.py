from __future__ import annotations

import mimetypes

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import admin_required
from apps.activity_logs.models import ActivityLog
from apps.activity_logs.services import log_activity
from apps.sharing.models import ContentShare
from apps.topics.models import Topic

from .forms import (
    ContentFileReplaceForm,
    ContentFileUploadForm,
    ContentForm,
)
from .models import Content, ContentFile
from .permissions import can_access_content
from .services import (
    add_files_to_content,
    delete_content,
    delete_content_file,
    move_content_file,
    replace_content_file,
)


@admin_required
def content_list(request):
    q = (request.GET.get("q") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()
    topic_filter = (request.GET.get("topic") or "").strip()

    contents = (
        Content.objects.select_related("topic", "created_by")
        .annotate(
            video_file_count=Count(
                "files",
                filter=Q(files__file_type=ContentFile.FileType.VIDEO),
                distinct=True,
            ),
            pdf_file_count=Count(
                "files",
                filter=Q(files__file_type=ContentFile.FileType.PDF),
                distinct=True,
            ),
            share_total=Count(
                "shares", filter=Q(shares__is_active=True), distinct=True
            ),
        )
    )
    if q:
        contents = contents.filter(
            Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(topic__name__icontains=q)
        )
    if status_filter in Content.Status.values:
        contents = contents.filter(status=status_filter)
    if topic_filter.isdigit():
        contents = contents.filter(topic_id=topic_filter)

    paginator = Paginator(contents.order_by("-created_at"), 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)

    return render(
        request,
        "dashboard/contents/list.html",
        {
            "page_obj": page_obj,
            "q": q,
            "status_filter": status_filter,
            "topic_filter": topic_filter,
            "querystring": params.urlencode(),
            "topics": Topic.objects.only("id", "name").order_by("name"),
            "statuses": Content.Status.choices,
        },
    )


@admin_required
def content_create(request):
    if request.method == "POST":
        form = ContentForm(request.POST, request.FILES)
        if form.is_valid():
            content = form.save(commit=False)
            content.created_by = request.user
            content.save()
            log_activity(
                request.user,
                ActivityLog.Type.CONTENT_CREATE,
                content=content,
                request=request,
                metadata={"status": content.status},
            )
            messages.success(
                request,
                "Content created. Add videos or PDF documents below, then publish it.",
            )
            return redirect("contents_admin:detail", pk=content.pk)
        messages.error(request, "Please correct the highlighted fields.")
    else:
        form = ContentForm()

    return render(
        request,
        "dashboard/contents/form.html",
        {"form": form, "is_create": True},
    )


@admin_required
def content_detail(request, pk):
    content = get_object_or_404(
        Content.objects.select_related("topic", "created_by"), pk=pk
    )
    files = content.files.all()
    share_q = (request.GET.get("share_q") or "").strip()
    shares = content.shares.filter(is_active=True).select_related(
        "student", "shared_by"
    )
    if share_q:
        shares = shares.filter(
            Q(student__full_name__icontains=share_q)
            | Q(student__username__icontains=share_q)
            | Q(student__email__icontains=share_q)
            | Q(student__contact_number__icontains=share_q)
        )
    shares = shares.order_by("-shared_at")

    recent_activity = (
        ActivityLog.objects.filter(content=content)
        .select_related("user")
        .order_by("-timestamp")[:8]
    )

    return render(
        request,
        "dashboard/contents/detail.html",
        {
            "content": content,
            "files": files,
            "video_count": files.filter(file_type=ContentFile.FileType.VIDEO).count(),
            "pdf_count": files.filter(file_type=ContentFile.FileType.PDF).count(),
            "shares": shares,
            "share_q": share_q,
            "active_share_count": content.shares.filter(is_active=True).count(),
            "upload_form": ContentFileUploadForm(),
            "recent_activity": recent_activity,
            "max_video_mb": settings.MAX_VIDEO_UPLOAD_MB,
            "max_pdf_mb": settings.MAX_PDF_UPLOAD_MB,
        },
    )


@admin_required
def content_edit(request, pk):
    content = get_object_or_404(Content, pk=pk)
    if request.method == "POST":
        form = ContentForm(request.POST, request.FILES, instance=content)
        if form.is_valid():
            content = form.save()
            log_activity(
                request.user,
                ActivityLog.Type.CONTENT_UPDATE,
                content=content,
                request=request,
                metadata={"status": content.status, "title": content.title},
            )
            messages.success(request, "Content details updated.")
            return redirect("contents_admin:detail", pk=content.pk)
        messages.error(request, "Please correct the highlighted fields.")
    else:
        form = ContentForm(instance=content)

    return render(
        request,
        "dashboard/contents/form.html",
        {"form": form, "content": content, "is_create": False},
    )


@admin_required
@require_POST
def content_archive(request, pk):
    content = get_object_or_404(Content, pk=pk)
    content.status = Content.Status.ARCHIVED
    content.save(update_fields=["status", "updated_at"])
    log_activity(
        request.user,
        ActivityLog.Type.CONTENT_ARCHIVE,
        content=content,
        request=request,
    )
    messages.success(request, f"“{content.title}” archived. Students no longer see it.")
    return redirect("contents_admin:detail", pk=content.pk)


@admin_required
@require_POST
def content_delete(request, pk):
    content = get_object_or_404(Content, pk=pk)
    title = content.title
    delete_content(content, request.user)
    messages.success(request, f"“{title}” and all of its files were deleted.")
    return redirect("contents_admin:list")


@admin_required
@require_POST
def file_upload(request, pk):
    content = get_object_or_404(Content, pk=pk)
    form = ContentFileUploadForm(request.POST, request.FILES)
    if form.is_valid():
        added = add_files_to_content(content, form.cleaned_data["files"], request.user)
        messages.success(
            request,
            f"{len(added)} file{'s' if len(added) != 1 else ''} added."
            + (
                " Videos are being prepared for secure streaming."
                if any(item.is_video for item in added)
                else ""
            ),
        )
    else:
        for error in form.errors.get("files", []):
            messages.error(request, error)
        messages.error(request, "No files were added.")
    return redirect("contents_admin:detail", pk=content.pk)


@admin_required
@require_POST
def file_delete(request, pk, file_uuid):
    content = get_object_or_404(Content, pk=pk)
    content_file = get_object_or_404(ContentFile, content=content, uuid=file_uuid)
    filename = content_file.original_filename
    delete_content_file(content_file, request.user)
    messages.success(request, f"“{filename}” removed.")
    return redirect("contents_admin:detail", pk=content.pk)


@admin_required
def file_replace(request, pk, file_uuid):
    content = get_object_or_404(Content, pk=pk)
    content_file = get_object_or_404(ContentFile, content=content, uuid=file_uuid)

    if request.method == "POST":
        form = ContentFileReplaceForm(
            request.POST, request.FILES, expected_type=content_file.file_type
        )
        if form.is_valid():
            replace_content_file(content_file, form.cleaned_data["file"], request.user)
            messages.success(request, f"“{content_file.original_filename}” replaced.")
            return redirect("contents_admin:detail", pk=content.pk)
        messages.error(request, "Please correct the highlighted fields.")
    else:
        form = ContentFileReplaceForm(expected_type=content_file.file_type)

    return render(
        request,
        "dashboard/contents/file_replace.html",
        {"form": form, "content": content, "content_file": content_file},
    )


@admin_required
@require_POST
def file_move(request, pk, file_uuid):
    content = get_object_or_404(Content, pk=pk)
    content_file = get_object_or_404(ContentFile, content=content, uuid=file_uuid)
    direction = request.POST.get("direction", "")
    if move_content_file(content_file, direction):
        messages.success(request, "File order updated.")
    else:
        messages.info(request, "That file is already at the edge of the list.")
    return redirect("contents_admin:detail", pk=content.pk)


def content_thumbnail(request, pk):
    """Guarded thumbnail delivery shared by admin and student pages."""
    content = get_object_or_404(Content, pk=pk)
    if not content.thumbnail:
        raise Http404
    if not can_access_content(request.user, content):
        raise Http404

    content_type = (
        mimetypes.guess_type(content.thumbnail.name)[0] or "image/jpeg"
    )
    try:
        return FileResponse(
            content.thumbnail.open("rb"),
            content_type=content_type,
            headers={
                "Cache-Control": "private, max-age=300",
                "X-Content-Type-Options": "nosniff",
            },
        )
    except FileNotFoundError:
        raise Http404
