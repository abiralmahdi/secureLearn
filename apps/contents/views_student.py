from __future__ import annotations

from django.core.paginator import Paginator
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404, render

from apps.accounts.permissions import student_required
from apps.activity_logs.models import ActivityLog
from apps.activity_logs.services import log_activity
from apps.secure_links.models import MaskedLinkAccess
from apps.sharing.models import ContentShare
from apps.topics.models import Topic

from .models import Content, ContentFile
from .permissions import accessible_contents, can_access_content


def _material_annotations(queryset, user):
    return queryset.annotate(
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
        shared_at=Max(
            "shares__shared_at",
            filter=Q(shares__student=user, shares__is_active=True),
        ),
    )


@student_required
def dashboard(request):
    materials = _material_annotations(accessible_contents(request.user), request.user)
    total_content = materials.count()
    total_topics = materials.values("topic_id").distinct().count()

    recent = materials.order_by("-shared_at", "-created_at")[:6]
    recent_shares = (
        ContentShare.objects.filter(
            student=request.user,
            is_active=True,
            content__status=Content.Status.PUBLISHED,
            content__topic__status=Topic.Status.ACTIVE,
        )
        .select_related("content", "content__topic", "shared_by")
        .order_by("-shared_at")[:6]
    )

    secure_link_accesses = list(
        MaskedLinkAccess.objects.filter(user=request.user)
        .select_related("link")
        .order_by("used_at", "link__expires_at")
    )
    available_secure_links = [
        access for access in secure_link_accesses if access.status == "available"
    ][:4]

    return render(
        request,
        "student/dashboard.html",
        {
            "total_content": total_content,
            "total_topics": total_topics,
            "recent_contents": recent,
            "recent_shares": recent_shares,
            "available_secure_links": available_secure_links,
            "available_secure_link_count": len(available_secure_links),
        },
    )


@student_required
def materials(request):
    q = (request.GET.get("q") or "").strip()
    topic_filter = (request.GET.get("topic") or "").strip()

    queryset = _material_annotations(accessible_contents(request.user), request.user)
    if q:
        queryset = queryset.filter(
            Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(topic__name__icontains=q)
        )
    if topic_filter.isdigit():
        queryset = queryset.filter(topic_id=topic_filter)

    topic_options = (
        Topic.objects.filter(
            status=Topic.Status.ACTIVE,
            contents__status=Content.Status.PUBLISHED,
            contents__shares__student=request.user,
            contents__shares__is_active=True,
        )
        .annotate(
            item_count=Count(
                "contents",
                filter=Q(
                    contents__status=Content.Status.PUBLISHED,
                    contents__shares__student=request.user,
                    contents__shares__is_active=True,
                ),
                distinct=True,
            )
        )
        .distinct()
        .order_by("name")
    )

    paginator = Paginator(queryset.order_by("-shared_at", "-created_at"), 9)
    page_obj = paginator.get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)

    return render(
        request,
        "student/materials.html",
        {
            "page_obj": page_obj,
            "q": q,
            "topic_filter": topic_filter,
            "topic_options": topic_options,
            "querystring": params.urlencode(),
        },
    )


@student_required
def content_detail(request, pk):
    content = get_object_or_404(
        Content.objects.select_related("topic"), pk=pk
    )
    if not can_access_content(request.user, content):
        # Return 404 rather than 403 so unshared content IDs are not confirmed.
        from django.http import Http404

        raise Http404

    files = content.files.all()
    videos = files.filter(file_type=ContentFile.FileType.VIDEO)
    pdfs = files.filter(file_type=ContentFile.FileType.PDF)

    log_activity(
        request.user,
        ActivityLog.Type.CONTENT_VIEW,
        content=content,
        request=request,
    )

    return render(
        request,
        "student/content_detail.html",
        {
            "content": content,
            "videos": videos,
            "pdfs": pdfs,
            "video_count": videos.count(),
            "pdf_count": pdfs.count(),
        },
    )
