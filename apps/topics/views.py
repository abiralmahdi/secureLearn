from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import admin_required, is_admin
from apps.activity_logs.models import ActivityLog
from apps.activity_logs.services import log_activity
from apps.contents.models import Content

from .forms import TopicForm
from .models import Topic


@admin_required
def topic_list(request):
    q = (request.GET.get("q") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()

    topics = Topic.objects.annotate(
        content_count=Count("contents", distinct=True),
        published_count=Count(
            "contents", filter=Q(contents__status=Content.Status.PUBLISHED), distinct=True
        ),
    )
    if q:
        topics = topics.filter(Q(name__icontains=q) | Q(description__icontains=q))
    if status_filter in Topic.Status.values:
        topics = topics.filter(status=status_filter)

    paginator = Paginator(topics.order_by("name"), 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)

    return render(
        request,
        "dashboard/topics/list.html",
        {
            "page_obj": page_obj,
            "q": q,
            "status_filter": status_filter,
            "querystring": params.urlencode(),
        },
    )


@admin_required
def topic_create(request):
    if request.method == "POST":
        form = TopicForm(request.POST, request.FILES)
        if form.is_valid():
            topic = form.save()
            log_activity(
                request.user,
                ActivityLog.Type.TOPIC_CREATE,
                request=request,
                metadata={"topic_id": topic.pk, "name": topic.name},
            )
            messages.success(request, f"Topic “{topic.name}” created.")
            return redirect("topics:list")
        messages.error(request, "Please correct the highlighted fields.")
    else:
        form = TopicForm()
    return render(request, "dashboard/topics/form.html", {"form": form, "is_create": True})


@admin_required
def topic_edit(request, pk):
    topic = get_object_or_404(Topic, pk=pk)
    if request.method == "POST":
        form = TopicForm(request.POST, request.FILES, instance=topic)
        if form.is_valid():
            topic = form.save()
            log_activity(
                request.user,
                ActivityLog.Type.TOPIC_UPDATE,
                request=request,
                metadata={"topic_id": topic.pk, "name": topic.name},
            )
            messages.success(request, f"Topic “{topic.name}” updated.")
            return redirect("topics:list")
        messages.error(request, "Please correct the highlighted fields.")
    else:
        form = TopicForm(instance=topic)
    return render(
        request,
        "dashboard/topics/form.html",
        {"form": form, "topic": topic, "is_create": False},
    )


@admin_required
@require_POST
def topic_delete(request, pk):
    topic = get_object_or_404(Topic, pk=pk)
    if topic.contents.exists():
        messages.error(
            request,
            "This topic still contains content. Move or delete that content first.",
        )
        return redirect("topics:list")
    name = topic.name
    log_activity(
        request.user,
        ActivityLog.Type.TOPIC_DELETE,
        request=request,
        metadata={"topic_id": topic.pk, "name": name},
    )
    topic.delete()
    messages.success(request, f"Topic “{name}” deleted.")
    return redirect("topics:list")


# ---------------------------------------------------------------------------
# Guarded thumbnail delivery
# ---------------------------------------------------------------------------
def topic_thumbnail(request, pk):
    """Serve a topic thumbnail only to admins or students with shared content."""
    from django.http import FileResponse, Http404

    from apps.accounts.permissions import is_student

    topic = get_object_or_404(Topic, pk=pk)
    if not topic.thumbnail:
        raise Http404

    if is_admin(request.user):
        allowed = True
    elif is_student(request.user):
        allowed = Content.objects.filter(
            topic=topic,
            status=Content.Status.PUBLISHED,
            shares__student=request.user,
            shares__is_active=True,
        ).exists()
    else:
        allowed = False

    if not allowed:
        raise Http404

    try:
        return FileResponse(
            topic.thumbnail.open("rb"),
            content_type="image/jpeg",
            headers={
                "Cache-Control": "private, max-age=300",
                "X-Content-Type-Options": "nosniff",
            },
        )
    except FileNotFoundError:
        raise Http404
